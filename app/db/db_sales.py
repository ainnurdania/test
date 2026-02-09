"""
Database sales module (Polars).
"""
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional
import polars as pl
from decimal import Decimal, ROUND_HALF_UP

from app.db.db_tasks import DBTasks
from app.processor.client_processor_registry import processor_registry


# --------------------------------------------------
# Utilities
# --------------------------------------------------
def round_half_up_expr(expr: pl.Expr, decimals: int = 2) -> pl.Expr:
    factor = 10 ** decimals
    return (expr * factor).round(0).truediv(factor)


# ==================================================
@dataclass
class DBSales(DBTasks):
    """Class for sales-related database methods (Polars)."""

    # ==================================================
    # SALES QUOTATION
    # ==================================================
    def get_detailed_sales_quotation_master(
        self,
        start_date: date,
        end_date: date,
        salesperson: Optional[str] = None,
    ) -> pl.DataFrame:

        quotation_detail = self.get_table("sales_quotationdetail")
        task_df = self.get_task_df_by_posting_date(
            "Sales Quotation", start_date, end_date
        )
        task_req = self.get_table("core_taskrequirement")
        quotation_req = self.get_table("sales_quotationrequirement")

        df = (
            task_df
            .filter(
                (pl.col("task_category") == "SAL") &
                (pl.col("task_type") == "Quotation") &
                (pl.col("Site") == self.site_name_str)
            )
            .join(quotation_detail, on="task_id", how="inner")
            .drop([
                "id", "task_type", "task_category",
                "job_type", "project_type", "posting_date"
            ])
            .rename({
                "status": "Task Status",
                "task_timestamp": "Datetime",
                "task_ref": "Reference",
                "task_remark": "Remark",
                "task_description": "Description",
                "address_city": "City",
                "address_country": "Country",
                "address_line0": "Address Line 1",
                "address_line1": "Address Line 2",
                "address_line2": "Address Line 3",
                "address_postal_code": "Post Code",
                "address_state": "State",
                "contact_person": "Contact Person",
            })
            .join(
                self.simplified_sales_customer,
                left_on="customer_id", right_on="id", how="left"
            )
            .drop(["customer_id", "id"])
            .join(
                self.simplified_sales_salesperson,
                left_on="salesperson_id", right_on="id", how="left"
            )
            .drop(["salesperson_id", "id"])
            .join(task_req, on="task_id", how="left")
            .filter(pl.col("status") != "CNC")
            .drop("location_id")
            .rename({
                "id": "requirement_id",
                "status": "Requirement Status",
                "quantity": "Quantity",
            })
            .join(
                self.simplified_core_item,
                left_on="item_id", right_on="id", how="left"
            )
            .drop(["item_id","Company"])
            .join(
                quotation_req,
                on="requirement_id", how="left"
            )
            .drop([
                "id", "requirement_id",
                "exemption_certificate_id", "link"
            ])
            .join(
                self.simplified_core_salesservicetax,
                left_on="sst_id", right_on="id", how="left"
            )
            .drop(["sst_id"])
            .with_columns([
                round_half_up_expr(
                    (pl.col("unit_price") - pl.col("discount")) *
                    (1 + pl.col("Tax Rate") / 100)
                ).alias("Net Price (Unit)"),

                round_half_up_expr(
                    pl.col("Quantity") * pl.col("unit_price")
                ).alias("Subtotal"),

                round_half_up_expr(
                    pl.col("Quantity") *
                    (
                        (pl.col("unit_price") - pl.col("discount")) *
                        (1 + pl.col("Tax Rate") / 100)
                    )
                ).alias("Net Total"),
            ])
            .rename({
                "unit_price": "Gross Price (Unit)",
                "remark": "Requirement Description",
                "discount": "Discount",
            })
            .fill_null("")
        )

        processed = processor_registry.call_processor_method(
            "process_df_by_sku", self, df
        )
        if processed is not None:
            df = processed

        if salesperson:
            df = df.filter(pl.col("Salesperson") == salesperson)

        return df

    # ==================================================
    def get_condensed_sales_quotation_master(
        self, start_date: date, end_date: date
    ) -> pl.DataFrame:

        df = self.get_detailed_sales_quotation_master(start_date, end_date)

        sums = (
            df
            .group_by("Reference")
            .agg([
                pl.col("Subtotal").sum(),
                pl.col("Net Total").sum(),
            ])
        )

        return (
            df
            .drop(["Subtotal", "Net Total"])
            .unique(subset=["Reference"])
            .join(sums, on="Reference", how="left")
            .drop([
                "Quantity", "Name", "SKU",
                "Gross Price (Unit)",
                "Requirement Description",
                "Net Price (Unit)",
            ])
        )

    # ==================================================
    # SALES INVOICE (condensed patterns reused)
    # ==================================================
    def get_sst_report(self, start_date: date, end_date: date) -> pl.DataFrame:
        df = self.get_detailed_sales_invoice_master(start_date, end_date)

        return (
            df
            .with_columns(
                pl.col("Posting Date")
                .str.strptime(pl.Date, strict=False)
            )
            .group_by([
                "Posting Date",
                "Reference",
                "SO Reference",
                "Customer",
                "Name",
                "SKU",
                "Tax Code",
                "Tax Rate",
            ])
            .agg([
                pl.col("Quantity").sum().alias("Total Quantity"),
                pl.col("Subtotal").sum().alias("Gross Amount"),
                pl.col("Tax (Total)").sum().alias("Tax Amount"),
                pl.col("Net Total").sum().alias("Net Total"),
            ])
            .sort("Posting Date")
        )

    def get_detailed_sales_order_master(
        self,
        start_date: date,
        end_date: date,
    ) -> pl.DataFrame:
        """
        Get detailed sales order master data (Polars).
        """

        # --- Load base tables ---
        sales_salesorderdetail = self.get_table("sales_salesorderdetail")
        task_df = self.get_task_df_by_posting_date(
            "Sales Order", start_date, end_date
        )
        core_taskrequirement = self.get_table("core_taskrequirement")
        sales_salesorderrequirement = self.get_table("sales_salesorderrequirement")
        core_tasktransaction = self.get_table("core_tasktransaction")

        # --- Filter task data ---
        task_df = (
            task_df
            .filter(pl.col("task_type") == "Sales Order")
            .filter(pl.col("Site") == self.site_name_str)
        )

        # --- Merge task + order detail ---
        sales_order_df = (
            task_df
            .join(
                sales_salesorderdetail,
                on="task_id",
                how="left",
                suffix="_order",
            )
            .drop(
                [
                    "id",
                    "task_type",
                    "task_category",
                    "job_type",
                    "project_type",
                    "quotation_task_id",
                    "purchase_order_pdf_document_id",
                    "posting_date",
                ],
                strict=False,
            )
            .rename(
                {
                    "status": "Task Status",
                    "task_timestamp": "Datetime",
                    "task_ref": "Reference",
                    "task_remark": "Remark",
                    "task_description": "Description",
                    "address_city": "City",
                    "address_country": "Country",
                    "address_line0": "Address Line 1",
                    "address_line1": "Address Line 2",
                    "address_line2": "Address Line 3",
                    "address_postal_code": "Post Code",
                    "address_state": "State",
                    "contact_person": "Contact Person",
                    "purchase_order_ref": "PO Ref",
                },
                strict=False,
            )
        )

        # --- Merge customer ---
        sales_order_df = (
            sales_order_df
            .join(
                self.simplified_sales_customer,
                left_on="customer_id",
                right_on="id",
                how="left",
            )
            .drop(["customer_id", "id"], strict=False)
        )

        # --- Merge salesperson ---
        sales_order_df = (
            sales_order_df
            .join(
                self.simplified_sales_salesperson,
                left_on="salesperson_id",
                right_on="id",
                how="left",
            )
            .drop(["salesperson_id", "id"], strict=False)
        )

        # --- Merge task requirements ---
        sales_order_df = (
            sales_order_df
            .join(
                core_taskrequirement,
                on="task_id",
                how="left",
                suffix="_req",
            )
            .filter(pl.col("status") != "CNC")
            .drop(["location_id"], strict=False)
            .rename(
                {
                    "id": "requirement_id",
                    "status": "Requirement Status",
                    "quantity": "Expected Quantity",
                }
            )
        )

        # --- Merge item ---
        sales_order_df = (
            sales_order_df
            .join(
                self.simplified_core_item,
                left_on="item_id",
                right_on="id",
                how="left",
                suffix="_item",
            )
            .drop(["item_id", "id", "Company"], strict=False)
        )

        # --- Merge order requirement ---
        sales_order_df = (
            sales_order_df
            .join(
                sales_salesorderrequirement,
                on="requirement_id",
                how="left",
                suffix="_order_req",
            )
            .drop(["id"], strict=False)
        )

        # --- Merge tax ---
        sales_order_df = (
            sales_order_df
            .join(
                self.simplified_core_salesservicetax,
                left_on="sst_id",
                right_on="id",
                how="left",
                suffix="_tax",
            )
            .drop(["sst_id", "id"], strict=False)
        )

        # --- Price & margin calculations ---
        sales_order_df = sales_order_df.with_columns(
            [
                (pl.col("unit_price") * (1 + pl.col("Tax Rate") / 100))
                .round(2)
                .alias("Net Price (Unit)"),

                (pl.col("Expected Quantity") * pl.col("unit_price"))
                .alias("Subtotal"),

                pl.col("unit_cost").fill_null(0).alias("Unit Cost"),
            ]
        ).with_columns(
            [   (pl.col("Expected Quantity") * pl.col("Net Price (Unit)"))
                .alias("Net Total"),
                
                (pl.col("Expected Quantity") * pl.col("Unit Cost"))
                .alias("Total Cost"),

                (pl.col("unit_price") - pl.col("Unit Cost"))
                .alias("Unit Margin"),

                ((pl.col("unit_price") - pl.col("Unit Cost")) * pl.col("Expected Quantity"))
                .alias("Total Margin"),
            ]
        ).rename(
            {
                "unit_price": "Gross Price (Unit)",
                "remark": "Requirement Description",
            }
        )

        # --- Merge exemption certificate ---
        sales_order_df = (
            sales_order_df
            .join(
                self.simplified_core_exemptioncertificate,
                left_on="exemption_certificate_id",
                right_on="id",
                how="left",
                suffix="_cert",
            )
            .drop(["exemption_certificate_id", "id"], strict=False)
            .fill_null("")
        )

        # --- Shipped quantity aggregation ---
        shipped_qty_df = (
            core_tasktransaction
            .group_by("requirement_id")
            .agg(pl.col("quantity").abs().sum().alias("Shipped_Quantity"))
        )

        sales_order_df = (
            sales_order_df
            .join(
                shipped_qty_df,
                on="requirement_id",
                how="left",
            )
            .with_columns(
                [
                    pl.col("Shipped_Quantity").fill_null(0),
                    (
                        pl.col("Expected Quantity")
                        - pl.col("Shipped_Quantity").abs()
                    ).alias("Remaining_Quantity"),
                ]
            )
        )

        # --- Optional SKU processor ---
        processed_df = processor_registry.call_processor_method(
            "process_df_by_sku",
            self,
            sales_order_df,
        )

        if processed_df is not None:
            sales_order_df = processed_df

        return sales_order_df


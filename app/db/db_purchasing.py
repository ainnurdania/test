"""
Purchasing-related database methods (Polars).
"""
from dataclasses import dataclass
from datetime import date
import polars as pl

from app.db.db_sales import DBSales
from app.processor.client_processor_registry import processor_registry


@dataclass
class DBPurchasing(DBSales):
    """Class for purchasing-related database methods (Polars)."""

    # ======================================================
    # Purchase Order – Detailed
    # ======================================================
    def get_detailed_purchase_order_master(
        self,
        start_date: date,
        end_date: date
    ) -> pl.DataFrame:

        purchasing_purchaseorderdetail = self.get_table(
            "purchasing_purchaseorderdetail"
        )

        task_df = self.get_task_df_by_posting_date(
            "Purchase Order", start_date, end_date
        )

        core_taskrequirement = self.get_table("core_taskrequirement")
        latest_task_status_df = self.get_latest_task_status_df(start_date, end_date)
        purchasing_purchaseorderrequirement = self.get_table(
            "purchasing_purchaseorderrequirement"
        )

        df = (
            task_df
            .filter(
                (pl.col("task_type") == "Purchase Order") &
                (pl.col("Site") == self.site_name_str)
            )
            .join(
                purchasing_purchaseorderdetail,
                on="task_id",
                how="inner"
            )
            .drop(["id", "task_type", "task_category"])
            .rename({
                # "task_timestamp": "Datetime",
                "task_ref": "Reference",
                "task_remark": "Remark",
                "task_description": "Description",
                # "posting_date": "Posting Date",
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
                self.simplified_purchasing_supplier,
                left_on="supplier_id",
                right_on="id",
                how="left"
            )
            .drop(["supplier_id","quotation_task_id"])
            # .rename({"purchase_order_ref": "PO Ref"})
            .join(
                core_taskrequirement,
                on="task_id",
                how="left"
            )
            .filter(pl.col("status") != "CNC")
            .drop("location_id")
            .rename({
                "id": "requirement_id",
                "status": "Requirement Status",
                "quantity": "Quantity Ordered",
            })
            .join(
                self.simplified_core_item,
                left_on="item_id",
                right_on="id",
                how="left"
            )
            .drop(["item_id", "Company"])
            .join(
                purchasing_purchaseorderrequirement,
                on="requirement_id",
                how="left"
            )
            .drop("id")
            .join(
                self.simplified_core_salesservicetax,
                left_on="sst_id",
                right_on="id",
                how="left"
            )
            .drop(["sst_id"])
            .with_columns([
                (
                    pl.col("unit_price") *
                    (1 + pl.col("Tax Rate") / 100)
                ).round(2).alias("Net Price (Unit)"),

                (pl.col("Quantity Ordered") * pl.col("unit_price"))
                .alias("Subtotal"),

                (
                    pl.col("Quantity Ordered") *
                    (
                        pl.col("unit_price") *
                        (1 + pl.col("Tax Rate") / 100)
                    )
                ).alias("Net Total"),
            ])
            .rename({
                "unit_price": "Gross Price (Unit)",
                "remark": "Requirement Description",
            })
            .join(
                latest_task_status_df.select(["status", "task_id"]),
                on="task_id",
                how="left"
            )
            .rename({"status": "Status"})
            .fill_null("")
        )

        return df

    # ======================================================
    # Purchase Order – Condensed
    # ======================================================
    def get_condensed_purchase_order_master(
        self,
        start_date: date,
        end_date: date
    ) -> pl.DataFrame:

        detailed_df = self.get_detailed_purchase_order_master(
            start_date, end_date
        )

        sum_df = (
            detailed_df
            .group_by("Reference")
            .agg([
                pl.col("Subtotal").sum(),
                pl.col("Net Total").sum(),
            ])
        )

        condensed_df = (
            detailed_df
            .drop(["Subtotal", "Net Total"])
            .unique(subset=["Reference"])
            .join(sum_df, on="Reference", how="left")
            .rename({
                "expected_date": "Expected Date",
                "discount": "Discount",
                "litre_multiplier": "Litre Multiplier",
            })
            .select([
                "Reference",
                "Remark",
                "Description",
                "Posting Date",
                "Site",
                "City",
                "Country",
                "Address Line 1",
                "Address Line 2",
                "Address Line 3",
                "Post Code",
                "State",
                "Contact Person",
                "Supplier",
                "Quantity Ordered",
                "UOM",
                "Litre Multiplier",
                "Expected Date",
                "Discount",
                "Subtotal",
                "Net Total",
            ])
        )

        return condensed_df

    # ======================================================
    # Purchasing by SKU
    # ======================================================
    def get_purchasing_by_sku(self, start_date: date, end_date: date) -> pl.DataFrame:
        df = self.get_detailed_purchase_invoice_master(start_date, end_date)

        return (
            df
            .group_by(["SKU", "Name"])
            .agg([
                pl.col("Quantity").sum(),
                pl.col("Net Total").sum(),
            ])
        )

    # ======================================================
    # Purchasing by Supplier
    # ======================================================
    def get_purchasing_by_supplier(
        self, start_date: date, end_date: date
    ) -> pl.DataFrame:

        df = self.get_detailed_purchase_invoice_master(start_date, end_date)

        return (
            df
            .group_by(["Supplier", "Contact Person"])
            .agg([
                pl.col("Quantity").sum(),
                pl.col("Net Total").sum(),
            ])
        )

    # ======================================================
    # Purchasing by Region
    # ======================================================
    def get_purchasing_by_region(
        self, start_date: date, end_date: date
    ) -> pl.DataFrame:

        df = (
            self.get_detailed_purchase_invoice_master(start_date, end_date)
            .with_columns(
                pl.col("Net Total").cast(pl.Float64, strict=False)
            )
        )

        state_mapping = {
            "01": "Johor",
            "02": "Kedah",
            "03": "Kelantan",
            "04": "Melaka",
            "05": "Negeri Sembilan",
            "06": "Pahang",
            "07": "Pulau Pinang",
            "08": "Perak",
            "09": "Perlis",
            "10": "Selangor",
            "11": "Terengganu",
            "12": "Sabah",
            "13": "Sarawak",
            "14": "Wilayah Persekutuan Kuala Lumpur",
            "15": "Wilayah Persekutuan Labuan",
            "16": "Wilayah Persekutuan Putrajaya",
            "17": "Others",
        }

        sales_by_region = (
            df
            .with_columns(
                pl.col("State").replace(state_mapping)
            )
            .group_by("State")
            .agg([
                pl.col("Country").first(),
                pl.col("Net Total").sum(),
            ])
        )

        processed_df = processor_registry.call_processor_method(
            "process_df_by_region",
            self,
            sales_by_region,
        )

        return processed_df if processed_df is not None else sales_by_region

    def get_detailed_purchase_invoice_master(
        self, start_date: date, end_date: date
    ) -> pl.DataFrame:
        """
        Get detailed Purchase Invoice master data (Polars).
        """

        # -------------------------
        # Base tables
        # -------------------------
        task_df = self.get_task_df_by_posting_date(
            "Purchase Invoice", start_date, end_date
        )

        core_taskrequirement = self.get_table("core_taskrequirement")
        core_taskrequirementlink = self.get_table("core_taskrequirementlink")
        purchasing_invoicedetail = self.get_table("purchasing_invoicedetail")
        purchasing_invoicerequirement = self.get_table("purchasing_invoicerequirement")
        latest_status = self.get_latest_task_status_df(start_date, end_date)

        # -------------------------
        # Filter task layer
        # -------------------------
        df = (
            task_df
            .filter(
                (pl.col("task_category") == "PUR") &
                (pl.col("task_type") == "Invoice") &
                (pl.col("Site") == self.site_name_str)
            )
        )

        # -------------------------
        # Invoice requirement
        # -------------------------
        df = (
            df
            .join(core_taskrequirement, on="task_id", how="left")
            .filter(pl.col("status") != "CNC")
            .drop(["location_id", "status", "item_id", "quantity"], strict=False)
            .rename({"id": "invoice_requirement_id"})
        )

        # -------------------------
        # Invoice → GRN → PO requirement chain
        # -------------------------
        df = (
            df
            .join(
                core_taskrequirementlink,
                left_on="invoice_requirement_id",
                right_on="child_requirement_id",
                how="left"
            )
            .rename({"parent_requirement_id": "grn_requirement_id"})
            .drop(["child_requirement_id"], strict=False)
            .join(
                core_taskrequirementlink,
                left_on="grn_requirement_id",
                right_on="child_requirement_id",
                how="left"
            )
            .rename({"parent_requirement_id": "po_requirement_id"})
            .drop(
                ["grn_requirement_id", "child_requirement_id", "invoice_requirement_id"],
                strict=False
            )
        )

        # -------------------------
        # Pull PO task info
        # -------------------------
        df = (
            df
            .join(
                core_taskrequirement,
                left_on="po_requirement_id",
                right_on="id",
                how="left"
            )
            .rename({
                "task_id": "Task ID",
                "id": "requirement_id",
                "quantity": "Quantity",
                "status": "Requirement Status",
            })
            .drop(
                ["location_id", "item_id", "po_requirement_id"],
                strict=False
            )
        )

        # -------------------------
        # PO header
        # -------------------------
        df = (
            df
            .rename({"task_id_right": "purchase_order_task_id"})
            .join(
                self.simplified_po_task_df,
                left_on="purchase_order_task_id",
                right_on="task_id",
                how="left"
            )
            # .rename({
            #     "task_ref_x": "Reference",
            #     "task_ref_y": "PO Reference",
            # })
            # .drop(["task_id"], strict=False)
        )

        # -------------------------
        # Invoice detail
        # -------------------------
        df = (
            df
            .join(
                purchasing_invoicedetail,
                left_on="Task ID",
                right_on="task_id",
                how="left"
            )
            .with_columns(
                pl.when(pl.col("due_date").is_null())
                .then(pl.col("posting_date"))
                .otherwise(pl.col("due_date"))
                .alias("Due Date")
            )
            .rename({
                "task_remark": "Remark",
                "task_description": "Description",
                # "posting_date": "Posting Date",
                "address_city": "City",
                "address_country": "Country",
                "address_line0": "Address Line 1",
                "address_line1": "Address Line 2",
                "address_line2": "Address Line 3",
                "address_postal_code": "Postal Code",
                "address_state": "State",
                "contact_person": "Contact Person",
                # "payment_term": "Payment Term Days",
            })
            .drop(
                [
                    "lhdn_submission_id",
                    "lhdn_document_uuid",
                    "lhdn_document_long_id",
                    "jomeinvoice_uuid",
                    "jomeinvoice_failure_reason",
                    "jomeinvoice_rejected_reason",
                    "jomeinvoice_status",
                ],
                strict=False
            )
        )

        # -------------------------
        # Item + pricing
        # -------------------------
        df = (
            df
            .join(
                    core_taskrequirement.select(["id", "item_id"]),
                    left_on="requirement_id",
                    right_on="id",
                    how="left"
                )
            .drop("id")
            .join(self.simplified_core_item, left_on="item_id", right_on="id", how="left")
            .drop(["item_id", "Company"], strict=False)
            .join(
                purchasing_invoicerequirement,
                on="requirement_id",
                how="left"
            )
            .rename({
                "unit_price": "Gross Price (Unit)",
                "remark": "Requirement Description",
            })
            .with_columns([
                (pl.col("Quantity") * pl.col("Gross Price (Unit)")).alias("Subtotal")
            ])
        )

        # -------------------------
        # Tax
        # -------------------------
        df = (
            df
            .join(
                self.simplified_core_salesservicetax,
                left_on="sst_id",
                right_on="id",
                how="left"
            )
            .drop("sst_id", strict=False)
            .with_columns([
                (pl.col("Gross Price (Unit)") * pl.col("Tax Rate") / 100)
                .alias("Tax (Unit)"),
                (pl.col("Quantity") * pl.col("Gross Price (Unit)") * pl.col("Tax Rate") / 100)
                .alias("Tax (Total)"),
            ])
            .with_columns([
                (pl.col("Gross Price (Unit)") + pl.col("Tax (Unit)"))
                .round(2)
                .alias("Net Price (Unit)"),
                (pl.col("Quantity") * (pl.col("Gross Price (Unit)") + pl.col("Tax (Unit)")))
                .alias("Net Total"),
            ])
        )

        # -------------------------
        # Exemption + status
        # -------------------------
        df = (
            df
            .join(
                self.simplified_core_exemptioncertificate,
                left_on="exemption_certificate_id",
                right_on="id",
                how="left"
            )
            .drop(["exemption_certificate_id", "id"], strict=False)
            .join(
                latest_status.select(["task_id", "status"]),
                left_on="Task ID",
                right_on="task_id",
                how="left"
            )
            .rename({"status": "Status"})
            .drop(["task_id", "requirement_id"], strict=False)
            .fill_null("")
        )

        return df


    

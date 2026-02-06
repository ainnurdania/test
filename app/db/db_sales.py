"""Database sales module."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Optional
from sqlalchemy import create_engine
import pandas as pd
import numpy as np

from app.db.db_tasks import DBTasks
from app.processors.client_processor_registry import processor_registry
from decimal import Decimal, ROUND_HALF_UP

def round_half_up(x):
        return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
@dataclass
class DBSales(DBTasks):
    """Class for sales-related database methods."""

    def get_detailed_sales_quotation_master(
        self, start_date: date, end_date: date, salesperson: Optional[str] = None
    ):
        """
        Get detailed sales quotation master data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with detailed sales quotation data
        """
        sales_quotationdetail = self.get_table("sales_quotationdetail")
        task_df = self.get_task_df_by_posting_date(
            "Sales Quotation", start_date, end_date
        )
        core_taskrequirement = self.get_table("core_taskrequirement")
        sales_quotationrequirement = self.get_table(
            "sales_quotationrequirement"
        )

        sales_quotation_task_df = (
            task_df.loc[lambda x: x["task_category"] == "SAL"]
            .loc[lambda x: x["task_type"] == "Quotation"]
            .loc[lambda x: x["Site"] == self.site_name_str]
            .merge(
                sales_quotationdetail,
                left_on="task_id",
                right_on="task_id",
            )
            .drop(
                columns=[
                    "id",
                    "task_type",
                    "task_category",
                    "job_type",
                    "project_type",
                    "posting_date"
                ]
            )
            .rename(
                columns={
                    "status": "Task Status",
                    "task_timestamp": "Datetime",
                    "task_ref": "Reference",
                    "task_remark": "Remark",
                    "task_description": "Description",
                    "task_type": "Description",
                    # "posting_date": "Posting Date",
                    "address_city": "City",
                    "address_country": "Country",
                    "address_line0": "Address Line 1",
                    "address_line1": "Address Line 2",
                    "address_line2": "Address Line 3",
                    "address_postal_code": "Post Code",
                    "address_state": "State",
                    "contact_person": "Contact Person",
                }
            )
            .merge(
                self.simplified_sales_customer,
                how="left",
                left_on="customer_id",
                right_on="id",
            )
            .drop(columns=["customer_id", "id"])
            .merge(
                self.simplified_sales_salesperson,
                how="left",
                left_on="salesperson_id",
                right_on="id",
            )
            .drop(columns=["salesperson_id", "id"])
            # Sales Order specific columns
            .rename(
                columns={
                    "purchase_order_ref": "PO Ref",
                }
            )
            .merge(
                core_taskrequirement,
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .query('status != "CNC"')  # filter out CNC rows
            .drop(columns=["location_id"])
            .rename(
                columns={
                    "id": "requirement_id",
                    "status": "Requirement Status",
                    "quantity": "Quantity",
                }
            )
            .merge(
                self.simplified_core_item, 
                how="left", 
                left_on="item_id", 
                right_on="id"
            )
            .drop(columns=["item_id", "id", "Company"])
            .merge(
                sales_quotationrequirement,
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .drop(
                columns=[
                    "id",
                    "requirement_id",
                    "exemption_certificate_id",
                    "link",
                ]
            )
            .merge(
                self.simplified_core_salesservicetax,
                how="left",
                left_on="sst_id",
                right_on="id",
            )
            .drop(columns=["sst_id", "id"])
            .assign(
                net_unit_price=lambda line: round(
                    (line["unit_price"] - line["discount"])
                    * (1 + line["Tax Rate"] / 100),
                    2,
                )
                .round(2)
            )
            .assign(
                subtotal=lambda line: (
                    line["Quantity"] * line["unit_price"]
                )
                .round(2)
            )
            .assign(
                net_total=lambda line: (
                    line["Quantity"] * line["net_unit_price"]
                )
                .round(2)
            )
            .rename(
                columns={
                    "unit_price": "Gross Price (Unit)",
                    "net_unit_price": "Net Price (Unit)",
                    "remark": "Requirement Description",
                    "discount": "Discount",
                    "subtotal": "Subtotal",
                    "net_total": "Net Total",
                }
            )
            .fillna("")
        )

        # Process sales quotation data using the appropriate client processor
        processed_df = processor_registry.call_processor_method(
            'process_df_by_sku',
            self,
            sales_quotation_task_df
        )
        
        # If the processor method doesn't exist or returns None, use the original value
        if processed_df is not None:
            sales_quotation_task_df = processed_df

        if salesperson:
            sales_quotation_task_df = sales_quotation_task_df[
                sales_quotation_task_df["Salesperson"] == salesperson
        ]
        
        # Columns to drop
        if self.site_name_str == "SCI HQ":
            columns_to_drop = [
                "task_id",
                "Description",
                "Site",
                "custom_data",
                "expiry_date",
                "pic_id",
                "Requirement Status",
                "Type",
                "UOM",
                "Discount",
                "expected_date",
                "Tax Code",
                "Tax Rate",
                "Post Code",
                "State",
            ]
        
            sales_quotation_task_df = sales_quotation_task_df.drop(
                columns=[col for col in columns_to_drop if col in sales_quotation_task_df.columns]
            )   
            
        return sales_quotation_task_df

    def get_condensed_sales_quotation_master(
        self, start_date: date, end_date: date
    ):
        """
        Get condensed sales quotation master data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with condensed sales quotation data
        """
        detailed_sales_quotation_master = (
            self.get_detailed_sales_quotation_master(
                start_date,
                end_date,
            )
        )

        sum_df = detailed_sales_quotation_master.groupby(
            "Reference",
            as_index=False,
        ).agg(
            {
                "Subtotal": "sum",
                "Net Total": "sum",
            }
        )

        condensed_sales_quotation_master = (
            detailed_sales_quotation_master
            .drop(columns=["Subtotal", "Net Total"])
            .drop_duplicates(subset=["Reference"])
            .merge(sum_df, on="Reference")
            .drop(
                columns=[
                    "Quantity",
                    # "Requirement Status",
                    "Name",
                    "SKU",
                    # "Type",
                    "Gross Price (Unit)",
                    "Requirement Description",
                    # "Tax Code",
                    # "Tax Rate",
                    "Net Price (Unit)",
                ]
            )
        )

        return condensed_sales_quotation_master

    def get_detailed_sales_invoice_master(
        self, start_date: date, end_date: date
    ):
        """
        Get detailed sales invoice master data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with detailed sales invoice data
        """
        sales_salesorderinvoicetasklink = self.get_table(
            "sales_salesorderinvoicetasklink"
        )
        sales_invoicedetail = self.get_table("sales_invoicedetail")
        task_df = self.get_task_df_by_posting_date(
            "Sales Invoice", start_date, end_date
        )
        core_exchangerate = self.get_table("core_exchangerate")
        core_taskrequirement = self.get_table("core_taskrequirement")
        sales_invoicerequirement = self.get_table("sales_invoicerequirement")

        sales_invoice_task_df = (
            task_df
            .loc[lambda x: x["task_category"] == "SAL"]
            .loc[lambda x: x["task_type"] == "Invoice"]
            .loc[lambda x: x["Site"] == self.site_name_str]
            .merge(
                sales_salesorderinvoicetasklink,
                how="left",
                left_on="task_id",
                right_on="invoice_task_id",
            )
            .drop(
                columns=[
                    "invoice_task_id",
                    "id",
                    "task_type",
                    "task_category",
                ]
            )
            .drop_duplicates(subset=["task_id"])
            .merge(
                self.simplified_so_task_df,
                how="left",
                left_on="sales_order_task_id",
                right_on="task_id",
            )
            .drop(
                columns=[
                    "sales_order_task_id",
                    "task_id_y",
                ]
            )
            .rename(
                columns={
                    "task_id_x": "task_id",
                    "task_ref_x": "Reference",
                    "task_ref_y": "SO Reference",
                }
            )
        )

        if self.site_name_str == "SPI HQ":
        # Apply sorting and merge_asof only for SPI HQ
            
            sales_invoice_task_df = (
                sales_invoice_task_df
                .merge(
                    self.simplified_task_currency,
                    how="left",
                    left_on="task_id",
                    right_on="task_id",
                )
            )

            # Clean sales_invoice_task_df
            sales_invoice_task_df = sales_invoice_task_df[
                sales_invoice_task_df["currency_id"].notna()
            ].copy()

            # Ensure 'currency_id' is an integer after cleaning
            sales_invoice_task_df["currency_id"] = sales_invoice_task_df["currency_id"].astype(int)

            # Clean core_exchangerate
            core_exchangerate_cleaned = core_exchangerate[
                core_exchangerate["base_currency_id"].notna()
            ].copy()

            # Ensure 'currency_id' is an integer after cleaning
            core_exchangerate_cleaned["currency_id"] = core_exchangerate_cleaned["base_currency_id"].astype(int)
            core_exchangerate_cleaned["date"] = pd.to_datetime(core_exchangerate_cleaned["date"], errors="coerce")

            # Check data types for consistency
            print(sales_invoice_task_df["currency_id"].dtype)  # should be int64
            print(core_exchangerate_cleaned["currency_id"].dtype)  # should be int64

            # 🧮 Continue processing
            sales_invoice_task_df = (
                sales_invoice_task_df
                .sort_values("Posting Date")  # Required before merge_asof
                .pipe(
                    lambda df: pd.merge_asof(
                        df.assign(**{"Posting Date": pd.to_datetime(df["Posting Date"])}),
                        core_exchangerate_cleaned
                            .assign(date=pd.to_datetime(core_exchangerate_cleaned["date"], errors="coerce"))
                            # .rename(columns={"base_currency_id": "currency_id"})
                            .sort_values("date"),
                        by="currency_id",
                        left_on="Posting Date",
                        right_on="date",
                        direction="backward"
                    )
                )
                .assign(rate=lambda d: np.where(d["currency_id"] == 1, 1, d["rate"]))
                .drop(
                    columns=[
                        "id",
                        "company_id",
                        "currency_id",
                        "date",
                        "conversion_currency_id",
                    ]
                )
                .rename(
                    columns={
                        "rate": "Conversion Rate",
                    }
                )
            )
            
        sales_invoice_task_df = (
            sales_invoice_task_df
            .merge(
                sales_invoicedetail,
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .drop(
                columns=[
                    "id",
                    "lhdn_submission_id",
                    "lhdn_document_uuid",
                    "lhdn_document_long_id",
                    "jomeinvoice_uuid",
                    "jomeinvoice_failure_reason",
                    "jomeinvoice_rejected_reason",
                    "jomeinvoice_status",
                    # "posting_date"
                ]
            )
            .assign(due_date=lambda x: x["due_date"].fillna(x["posting_date"]))
            .rename(
                columns={
                    "task_ref": "Reference",
                    "task_remark": "Remark",
                    "task_description": "Description",
                    "task_type": "Type",
                    # "posting_date": "Posting Date",
                    "address_city": "City",
                    "address_country": "Country",
                    "address_line0": "Address Line 1",
                    "address_line1": "Address Line 2",
                    "address_line2": "Address Line 3",
                    "address_postal_code": "Post Code",
                    "address_state": "State",
                    "contact_person": "Contact Person",
                    "due_date": "Due Date",
                    "payment_term_days": "Payment Term Days",
                }
            )
            .merge(
                self.simplified_sales_salesperson,
                how="left",
                left_on="salesperson_id",
                right_on="id",
            )
            .drop(columns=["salesperson_id", "id","posting_date"])
            .merge(
                self.get_table("core_task"),
                how="left",
                left_on="outbound_task_id",
                right_on="id",
            )
            .drop(
                columns=[
                    "outbound_task_id",
                    "id",
                    "type_id",
                    "site_id",
                    "remark",
                    "description",
                    "created_date",
                ]
            )
            .rename(
                columns={
                    "ref": "Outbound Task Ref",
                }
            )
            .merge(
                core_taskrequirement,
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .query('status != "CNC"') # filter out CNC rows
            .drop(columns=["location_id"])
            .rename(
                columns={
                    "id": "requirement_id",
                    "status": "Requirement Status",
                    "quantity": "Quantity",
                }
            )
            .merge(
                self.simplified_core_item,
                how="left",
                left_on="item_id",
                right_on="id"
            )
            .drop(columns=["item_id", "id", "Company"])
            .merge(
                sales_invoicerequirement,
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .drop(
                columns=[
                    "id",
                ]
            )
            .rename(
                columns={
                    "unit_price": "Gross Price (Unit)",
                    "remark": "Requirement Description",
                }
            )
            .assign(
                subtotal=lambda df: df.apply(
                    lambda row:round_half_up(row["Quantity"] * row["Gross Price (Unit)"]),
                    axis=1
            ))
            .rename(columns={"subtotal": "Subtotal"})
            .merge(
                self.simplified_core_salesservicetax,
                how="left",
                left_on="sst_id",
                right_on="id",
            )
            .drop(columns=["sst_id", "id"])
            .assign(
                unit_tax=lambda line: line["Gross Price (Unit)"]
                * line["Tax Rate"]
                / 100,
                total_tax=lambda df: df.apply(
                        lambda row: round_half_up(row["unit_tax"] * row["Quantity"]),
                        axis=1
                    )            
            )
            .rename(
                columns={
                    "unit_tax": "Tax (Unit)",
                    "total_tax": "Tax (Total)",
                }
            )
            .drop(columns={"requirement_id"})
            .merge(
                self.get_table("core_item")[["id", "sku"]].rename(columns={"id":"item_id", "sku":"SKU"}),
                how="left",
                on="SKU"
            )
            .merge(
                self.get_table("sales_creditnotedetail")[["invoice_task_id","credit_note_task_id"]],
                how="left",
                left_on="task_id",
                right_on="invoice_task_id"
            )
            .drop(columns={"invoice_task_id"})
            .assign(
                cn_idx=lambda x: x.groupby(["credit_note_task_id","item_id"]).cumcount()
            )
            .merge(
                self.get_table("core_taskrequirement")[["task_id","id","item_id"]]
                .rename(columns={"task_id":"credit_note_task_id"})
                .sort_values(["credit_note_task_id","item_id","id"])
                .assign(
                    req_idx=lambda x: x.groupby(["credit_note_task_id","item_id"]).cumcount()
                ),
                how="left",
                left_on=["credit_note_task_id","item_id","cn_idx"],
                right_on=["credit_note_task_id","item_id","req_idx"]
            )
            .drop(columns=["cn_idx","req_idx", "credit_note_task_id"])
            .rename(columns={"id":"requirement_id"})
            .merge(
                self.get_table("sales_creditnoterequirement"),
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .drop(
                columns=[
                    "id",
                    "returned",
                    "exemption_certificate_id_y",
                    "remark",
                ]
            )
            .rename(
                columns={
                    "exemption_certificate_id_x": "exemption_certificate_id",
                    "unit_price": "Gross CN (Unit)",
                }
            )
            .merge(
                self.simplified_core_salesservicetax,
                how="left",
                left_on="sst_id",
                right_on="id",
            )
            .drop(columns=["sst_id", "id"])
            .rename(
                columns={
                    "Tax Code_x": "Tax Code",
                    "Tax Rate_x": "Tax Rate",
                    "Tax Code_y": "CN Tax Code",
                    "Tax Rate_y": "CN Tax Rate",
                }
            )
            .fillna(
                {
                    "Gross CN (Unit)": 0,
                    "CN Tax Code": "",
                    "CN Tax Rate": 0,
                }
            )
            .assign(
                unit_cn=lambda line: line["Gross CN (Unit)"]
                * (1 + line["CN Tax Rate"] / 100),
                total_cn=lambda line: line["unit_cn"] * line["Quantity"],
            )
            .rename(
                columns={
                    "unit_cn": "Net CN (Unit)",
                    "total_cn": "Net CN (Total)",
                }
            )
            .drop(columns={"requirement_id"})
            .merge(
                self.get_table("sales_debitnotedetail")[["invoice_task_id","debit_note_task_id"]],
                how="left",
                left_on="task_id",
                right_on="invoice_task_id"
            )
            .drop(columns={"invoice_task_id"})
            .assign(
                dn_idx=lambda x: x.groupby(["debit_note_task_id","item_id"]).cumcount()
            )
            .merge(
                self.get_table("core_taskrequirement")[["task_id","id","item_id"]]
                .rename(columns={"task_id":"debit_note_task_id"})
                .sort_values(["debit_note_task_id","item_id","id"])
                .assign(
                    req_idx=lambda x: x.groupby(["debit_note_task_id","item_id"]).cumcount()
                ),
                how="left",
                left_on=["debit_note_task_id","item_id","dn_idx"],
                right_on=["debit_note_task_id","item_id","req_idx"]
            )
            .drop(columns=["dn_idx","req_idx", "debit_note_task_id"])
            .rename(columns={"id":"requirement_id"})
            .merge(
                self.get_table("sales_debitnoterequirement"),
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .drop(
                columns=[
                    "id",
                    "exemption_certificate_id_y",
                    "remark",
                ]
            )
            .rename(
                columns={
                    "exemption_certificate_id_x": "exemption_certificate_id",
                    "unit_price": "Gross DN (Unit)",
                }
            )
            .merge(
                self.simplified_core_salesservicetax,
                how="left",
                left_on="sst_id",
                right_on="id",
            )
            .drop(columns=["sst_id", "id"])
            .rename(
                columns={
                    "Tax Code_x": "Tax Code",
                    "Tax Rate_x": "Tax Rate",
                    "Tax Code_y": "DN Tax Code",
                    "Tax Rate_y": "DN Tax Rate",
                }
            )
            .fillna(
                {
                    "Gross DN (Unit)": 0,
                    "DN Tax Code": "",
                    "DN Tax Rate": 0,
                }
            )
            .assign(
                unit_dn=lambda line: line["Gross DN (Unit)"]
                * (1 + line["DN Tax Rate"] / 100),
                total_dn=lambda line: line["unit_dn"] * line["Quantity"],
            )
            .rename(
                columns={
                    "unit_dn": "Net DN (Unit)",
                    "total_dn": "Net DN (Total)",
                }
            )
            .assign(
                net_unit_price=lambda line: round(
                    line["Gross Price (Unit)"]
                    + line["Tax (Unit)"]
                    - line["Net CN (Unit)"]
                    + line["Net DN (Unit)"],
                    3,
                )
            )
            .rename(
                columns={
                    "net_unit_price": "Net Price (Unit)",
                }
            )
            .assign(
                net_total=lambda df: df.apply(
                    lambda row: round_half_up(row["Quantity"] * row["Net Price (Unit)"]),
                    axis=1
                )
            )
            .rename(
                columns={
                    "net_total": "Net Total",
                }
            )
            .assign(
                exemption_certificate_id=lambda line: pd.to_numeric(
                    line["exemption_certificate_id"], errors="coerce"
                )
            )
            .merge(
                self.simplified_core_exemptioncertificate,
                how="left",
                left_on="exemption_certificate_id",
                right_on="id",
            )
            .drop(columns=["exemption_certificate_id", "id"])
            .drop(columns=["requirement_id"])
            .fillna("")
            .assign(
                **{
                    "Posting Date": lambda df: pd.to_datetime(
                        df["Posting Date"],
                        errors="coerce",
                        dayfirst=True
                    )
                }
            )
            .sort_values(by=["Posting Date"], ascending=False)
        )

        # Process sales invoice data using the appropriate client processor
        processed_df = processor_registry.call_processor_method(
            'process_df_by_sku',
            self,
            sales_invoice_task_df
        )
        
        # If the processor method doesn't exist or returns None, use the original value
        if processed_df is not None:
            sales_invoice_task_df = processed_df

        # Replace Site Name to shorter form
        sales_invoice_task_df["Site"] = sales_invoice_task_df["Site"].replace({
            "Kuantan": "KTN",
            "Rasa": "RASA",
            "Kluang": "KLG",
        })
        
        return sales_invoice_task_df

    def get_condensed_sales_invoice_master(
        self, start_date: date, end_date: date
    ):
        """
        Get condensed sales invoice master data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with condensed sales invoice data
        """
        detailed_sales_invoice_master = self.get_detailed_sales_invoice_master(
            start_date,
            end_date,
        )

        sum_df = detailed_sales_invoice_master.groupby(
            "Reference",
            as_index=False,
        ).agg(
            {
                "Subtotal": "sum",
                "Tax (Total)": "sum",
                "Net CN (Total)": "sum",
                "Net DN (Total)": "sum",
                "Net Total": "sum",
            }
        )

        aggregated_sales_invoice_payments = (
            self.get_table("sales_invoicepayment")
            .groupby(["task_id"])
            .agg(
                {
                    "amount": "sum",
                    "date": "last",
                }
            )
            .reset_index()
            .rename(
                columns={
                    "task_id": "invoice_task_id",
                    "amount": "Total Paid",
                    "date": "Latest Payment Date",
                }
            )
        )

        condensed_sales_invoice_master = (
            detailed_sales_invoice_master.drop(
                columns=[
                    "Subtotal",
                    "Tax (Total)",
                    "Net CN (Total)",
                    "Net DN (Total)",
                    "Net Total",
                ]
            )
            .drop_duplicates(subset=["Reference"])
            .merge(sum_df, on="Reference")
            .drop(
                columns=[
                    "Quantity",
                    "Requirement Status",
                    "Name",
                    "SKU",
                    "Type",
                    "Gross Price (Unit)",
                    "Requirement Description",
                    "Tax Code",
                    "Tax Rate",
                    "Net Price (Unit)",
                    "Exemption Certificate",
                ]
            )
            .merge(
                aggregated_sales_invoice_payments,
                how="left",
                left_on="task_id",
                right_on="invoice_task_id",
            )
            .drop(
                columns=[
                    "invoice_task_id",
                ]
            )
            .fillna(
                {
                    "Total Paid": 0,
                    "Latest Payment Date": "",
                }
            )
            .assign(
                Outstanding=lambda x: (
                    pd.to_numeric(x["Net Total"], errors="coerce") - 
                    pd.to_numeric(x["Total Paid"], errors="coerce")
                )
            )
            .assign(
                days_since_due=lambda x: (
                    datetime.today().date() - x["Due Date"]
                ).apply(lambda x: x.days)
            )
            .assign(
                days_overdue=lambda x: x["days_since_due"].where(
                    (x["days_since_due"] > 0) & (x["Outstanding"] > 0), 0
                )
            )
            .assign(
                overdue_category=lambda x: x["days_overdue"].apply(
                    self._get_overdue_category_from_days_overdue
                )
            )
            .drop(columns=["days_since_due"])
            .rename(
                columns={
                    "days_overdue": "Days Overdue",
                    "overdue_category": "Overdue Category",
                }
            )
        )

        return condensed_sales_invoice_master
    
    def get_sales_by_sku(self, start_date: date, end_date: date):
        """
        Get sales data grouped by SKU.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with sales data grouped by SKU
        """
        detailed_sales_invoice_master = self.get_detailed_sales_invoice_master(
            start_date,
            end_date,
        )

        # Ensure "Net Total" is numeric
        detailed_sales_invoice_master["Net Total"] = pd.to_numeric(
            detailed_sales_invoice_master["Net Total"], errors="coerce"
        )

        sales_by_sku = (
            detailed_sales_invoice_master.groupby(["SKU", "Name","Type"])
            .agg({
                "task_id": pd.Series.nunique,
                "Quantity": "sum", 
                "Net Total": "sum",
            })
            .reset_index()
            .rename(columns={
                "Net Total": "Total Sales",
                "task_id": "Number of Invoices"
            })
            .sort_values(by="Total Sales", ascending=False)
            # .head(10)
        )

        # Process sales by SKU using the appropriate client processor
        processed_df = processor_registry.call_processor_method(
            'process_df_by_sku',
            self,
            sales_by_sku
        )
        
        # If no processor is found or it doesn't have the method,
        # use the original dataframe
        if processed_df is None:
            return sales_by_sku
            
        return processed_df
    
    def get_sales_by_customer(self, start_date: date, end_date: date):
        """
        Get sales data grouped by SKU.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with sales data grouped by SKU
        """
        detailed_sales_invoice_master = self.get_detailed_sales_invoice_master(
            start_date,
            end_date,
        )

        # Ensure "Net Total & Quantity" is numeric
        detailed_sales_invoice_master[["Quantity", "Net Total"]] = (
            detailed_sales_invoice_master[["Quantity", "Net Total"]]
            .apply(pd.to_numeric, errors="coerce")
        )

        sales_by_customer = (
            detailed_sales_invoice_master.groupby(["Customer"])
            .agg({
                "task_id": pd.Series.nunique,
                "Quantity": "sum",
                "Net Total": "sum",
            })
            .reset_index()  # Ensure "Customer" remains a column
            .rename(columns={
                "Net Total": "Total Sales",
                "task_id": "Number of Invoices"
            })
            .sort_values(by="Total Sales", ascending=False)
            # .head(10)
            
        )       

        # Process sales by SKU using the appropriate client processor
        processed_df = processor_registry.call_processor_method(
            'process_df_by_customer',
            self,
            sales_by_customer
        )
        
        # If no processor is found or it doesn't have the method,
        # use the original dataframe
        if processed_df is None:
            return sales_by_customer
            
        return processed_df
    
    def get_sales_by_region(self, start_date: date, end_date: date):
        """
        Get sales data grouped by SKU.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with sales data grouped by SKU
        """
        detailed_sales_invoice_master = self.get_detailed_sales_invoice_master(
            start_date,
            end_date,
        )

        detailed_sales_invoice_master["Net Total"] = pd.to_numeric(
        detailed_sales_invoice_master["Net Total"], errors="coerce"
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
            "17": "Others"
        }

        state_code_to_region = {
            "01": "South",
            "02": "North",
            "03": "East Coast",
            "04": "South",
            "05": "South",
            "06": "East Coast",
            "07": "North",
            "08": "North",
            "09": "North",
            "10": "Central",
            "11": "East Coast",
            "12": "East Malaysia",
            "13": "East Malaysia",
            "14": "Central",
            "15": "East Malaysia",
            "16": "Central",
            "17": "Others"
        }

        # Apply mapping
        detailed_sales_invoice_master["State Code"] = detailed_sales_invoice_master["State"]
        detailed_sales_invoice_master["State"] = detailed_sales_invoice_master["State Code"].map(state_mapping)
        detailed_sales_invoice_master["Region"] = detailed_sales_invoice_master["State Code"].map(state_code_to_region)


        sales_by_region = (
            detailed_sales_invoice_master.groupby(["Region","Country"])
            .agg({
                "Customer": pd.Series.nunique,
                "task_id": pd.Series.nunique,
                "Net Total": "sum",
            })
            .rename(columns={
                "Net Total": "Total Sales",
                "Customer": "Number of Customers",
                "task_id": "Number of Invoices"
            })
            .reset_index()  # Ensure "Customer" remains a column
            .sort_values(by="Total Sales", ascending=False)
        )       

        # Process sales by SKU using the appropriate client processor
        processed_df = processor_registry.call_processor_method(
            'process_df_by_region',
            self,
            sales_by_region
        )
        
        # If no processor is found or it doesn't have the method,
        # use the original dataframe
        if processed_df is None:
            return sales_by_region
            
        return processed_df
    


    def get_detailed_sales_order_master(
        self, start_date: date, end_date: date
    ):
        """
        Get detailed sales order master data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with detailed sales order data
        """
        sales_salesorderdetail = self.get_table("sales_salesorderdetail")
        task_df = self.get_task_df_by_posting_date(
            "Sales Order", start_date, end_date
        )
        core_taskrequirement = self.get_table("core_taskrequirement")
        sales_salesorderrequirement = self.get_table(
            "sales_salesorderrequirement"
        )
        core_tasktransaction = self.get_table("core_tasktransaction")

        # First merge task data with order details
        sales_order_task_df = (
            task_df.loc[lambda x: x["task_type"] == "Sales Order"]
            .loc[lambda x: x["Site"] == self.site_name_str]
            .merge(
                sales_salesorderdetail,
                left_on="task_id",
                right_on="task_id",
                suffixes=('_task', '_order')
            )
            .drop(
                columns=[
                    "id",
                    "task_type",
                    "task_category",
                    "job_type",
                    "project_type",
                    "quotation_task_id",
                    "purchase_order_pdf_document_id",
                    "posting_date"
                ]
            )
            .rename(
                columns={
                    "status": "Task Status",
                    "task_timestamp": "Datetime",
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
                    "purchase_order_ref": "PO Ref",
                }
            )
        )

        # Merge with customer data
        sales_order_task_df = (
            sales_order_task_df.merge(
                self.simplified_sales_customer,
                how="left",
                left_on="customer_id",
                right_on="id",
            )
            .drop(columns=["customer_id", "id"])
        )

        # Merge with salesperson data
        sales_order_task_df = (
            sales_order_task_df.merge(
                self.simplified_sales_salesperson,
                how="left",
                left_on="salesperson_id",
                right_on="id",
            )
            .drop(columns=["salesperson_id", "id"])
        )

        # Merge with task requirements
        sales_order_task_df = (
            sales_order_task_df.merge(
                core_taskrequirement,
                how="left",
                left_on="task_id",
                right_on="task_id",
                suffixes=('', '_req')
            )
            .query('status != "CNC"')  # filter out CNC rows
            .drop(columns=["location_id"])
            .rename(
                columns={
                    "id": "requirement_id",
                    "status": "Requirement Status",
                    "quantity": "Expected Quantity",
                }
            )
        )

        # Merge with item data
        sales_order_task_df = (
            sales_order_task_df.merge(
                self.simplified_core_item, 
                how="left", 
                left_on="item_id", 
                right_on="id",
                suffixes=('', '_item')
            )
            .drop(columns=["item_id", "id", "Company"])
        )

        # Merge with order requirements
        sales_order_task_df = (
            sales_order_task_df.merge(
                sales_salesorderrequirement,
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
                suffixes=('', '_order_req')
            )
            .drop(
                columns=[
                    "id",
                    # "requirement_id",
                ]
            )
        )

        # Merge with tax data
        sales_order_task_df = (
            sales_order_task_df.merge(
                self.simplified_core_salesservicetax,
                how="left",
                left_on="sst_id",
                right_on="id",
                suffixes=('', '_tax')
            )
            .drop(columns=["sst_id", "id"])
        )

        # Calculate prices and totals
        sales_order_task_df = (
            sales_order_task_df
            .assign(
                net_unit_price=lambda line: round(
                    line["unit_price"] * (1 + line["Tax Rate"] / 100), 2
                )
            )
            .assign(
                subtotal=lambda line: (
                    line["Expected Quantity"] * line["unit_price"]
                )
            )
            .assign(
                net_total=lambda line: (
                    line["Expected Quantity"] * line["net_unit_price"]
                )
            )
            .assign(
                unit_cost=lambda df: df["unit_cost"].fillna(0)
            )
            .assign(
                total_cost=lambda df: df["Expected Quantity"] * df["unit_cost"]
            )
            .assign(
                unit_margin=lambda df: df["unit_price"] - df["unit_cost"]
            )
            .assign(
                total_margin=lambda df: df["unit_margin"] * df["Expected Quantity"]
            )
            .rename(
                columns={
                    "unit_price": "Gross Price (Unit)",
                    "net_unit_price": "Net Price (Unit)",
                    "remark": "Requirement Description",
                    "subtotal": "Subtotal",
                    "net_total": "Net Total",
                    "unit_cost": "Unit Cost",
                    "total_cost": "Total Cost",
                    "unit_margin": "Unit Margin",
                    "total_margin": "Total Margin",
                }
            )
        )

        # Merge with exemption certificate data
        sales_order_task_df = (
            sales_order_task_df.merge(
                self.simplified_core_exemptioncertificate,
                how="left",
                left_on="exemption_certificate_id",
                right_on="id",
                suffixes=('', '_cert')
            )
            .drop(columns=["exemption_certificate_id", "id"])
            .fillna("")
        )

        #  Aggregate total shipped quantity per requirement or task
        #  Assuming 'requirement_id' is the common key. Adjust if needed.
        shipped_qty_df = (
            core_tasktransaction
            .groupby("requirement_id", as_index=False)
            .agg(Shipped_Quantity=("quantity", lambda x: abs(x.sum())))
        )

        # Merge shipped quantities into sales_order_task_df
        sales_order_task_df = (
            sales_order_task_df
            .merge(
            shipped_qty_df,
            how="left",
            left_on="requirement_id",
            right_on="requirement_id"
            )
            .assign(Shipped_Quantity=lambda df: df["Shipped_Quantity"].fillna(0))
            # .drop(columns=["requirement_id"])
            .assign(
            Shipped_Quantity=lambda df: df["Shipped_Quantity"].fillna(0),
            Remaining_Quantity=lambda df: df["Expected Quantity"] - df["Shipped_Quantity"].abs()
            )

        )

        # Process sales order data using the appropriate client processor
        processed_df = processor_registry.call_processor_method(
            'process_df_by_sku',
            self,
            sales_order_task_df
        )
        
        # If the processor method doesn't exist or returns None, use the original value
        if processed_df is not None:
            sales_order_task_df = processed_df

        return sales_order_task_df

    def get_condensed_sales_order_master(
        self, start_date: date, end_date: date
    ):
        """
        Get condensed sales order master data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with condensed sales order data
        """
        detailed_sales_order_master = self.get_detailed_sales_order_master(
            start_date,
            end_date,
        )

        sum_df = detailed_sales_order_master.groupby(
            "Reference",
            as_index=False,
        ).agg(
            {
                "Subtotal": "sum",
                "Net Total": "sum",
                "Expected Quantity" : "sum",
                "Shipped_Quantity" : "sum",
                "Remaining_Quantity" : "sum",
                "Total Cost": "sum",
                "Unit Margin": "sum",  
                "Total Margin": "sum",
            }
        )
        condensed_sales_order_master = (
            detailed_sales_order_master.drop(
                columns=[
                    "Subtotal", 
                    "Net Total", 
                    "Expected Quantity",
                    "Shipped_Quantity", 
                    "Remaining_Quantity",               
                    "Total Cost",
                    "Unit Margin",
                    "Total Margin",
                ]
            )
            .drop_duplicates(subset=["Reference"])
            .merge(sum_df, on="Reference")
            .drop(
                columns=[
                    "Quantity",
                    "Requirement Status",
                    "Name",
                    "SKU",
                    "Type",
                    "Gross Price (Unit)",
                    "Requirement Description",
                    "Tax Code",
                    "Tax Rate",
                    "Net Price (Unit)",
                    "Exemption Certificate",
                ],
                errors="ignore"  # <-- this line avoids the KeyError
            )
        )

        return condensed_sales_order_master
    
    def get_detailed_credit_note(
        self, start_date: date, end_date: date
    ):
        """
        Get detailed Credit Note list data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with Credit Note list data
        """
        sales_creditnotedetail = self.get_table("sales_creditnotedetail")
        task_df = self.get_task_df_by_posting_date(
            "Credit Note", start_date, end_date
        )

        core_taskrequirement = self.get_table("core_taskrequirement")
        sales_creditnoterequirement = self.get_table(
            "sales_creditnoterequirement"
        )

        detailed_credit_note = (
            task_df.loc[lambda x: x["task_category"] == "SAL"]
            .loc[lambda x: x["task_type"] == "Credit Note"]
            .loc[lambda x: x["Site"] == self.site_name_str]
            .merge(
                sales_creditnotedetail,
                left_on="task_id",
                right_on="credit_note_task_id",
            )
            .drop(
                columns=[
                    "Posting Date",
                    "id",
                    "invoice_task_id",
                    "credit_note_task_id",
                    "jomeinvoice_uuid",
                    "lhdn_document_uuid",
                    "time_validated",
                ]
            )
            .merge(
                core_taskrequirement,
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .query('status != "CNC"')  # filter out CNC rows
            .drop(columns=["location_id"])
            .rename(
                columns={
                    "id": "requirement_id",
                    "status": "Requirement Status",
                    "quantity": "Quantity",
                }
            )
            .merge(
                self.simplified_core_item,
                how="left",
                left_on="item_id",
                right_on="id"
            )
            .drop(columns=["item_id", "id", "Company"])
            .merge(
                sales_creditnoterequirement,
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .drop(
                columns=[
                    "id",
                    "requirement_id",
                    "general_ledger_account_id",
                    "returned",
                    "exemption_certificate_id",
                    "remark",
                ]
            )
            .rename(
                columns={
                    "unit_price": "Gross CN (Unit)",
                    "remark": "Requirement Description",
                }
            )
            .merge(
                self.simplified_core_salesservicetax,
                how="left",
                left_on="sst_id",
                right_on="id",
            )
            .drop(columns=["sst_id", "id"])
            .rename(
                columns={
                    "Tax Code": "CN Tax Code",
                    "Tax Rate": "CN Tax Rate"
                }
            )
            .fillna(
                {
                    "Gross CN (Unit)": 0,
                    "CN Tax Code": "",
                    "CN Tax Rate": 0,
                }
            )
            .assign(
                unit_cn=lambda line: line["Gross CN (Unit)"]
                * (1 + line["CN Tax Rate"] / 100),
                total_cn=lambda line: line["unit_cn"] * line["Quantity"],
            )
            .rename(
                columns={
                    "unit_cn": "Net CN (Unit)",
                    "total_cn": "Net CN (Total)",
                    "task_ref": "Task Reference",
                    "task_remark": "Task Remark",
                    "task_description": "Description",
                    "task_type": "Task Type",
                    "issuance_date": "Issuance Date",
                    "e_invoice_type": "e-invoice type",
                }
            )
            .drop(columns=["task_category"])
            .pipe(
                lambda df: pd.concat(
                    [
                        df,
                        pd.DataFrame(
                            [
                                {
                                    df.columns[0]: "Grand Total",
                                    "Net CN (Total)": round(
                                        pd.to_numeric(df["Net CN (Total)"], errors="coerce")
                                        .fillna(0)
                                        .sum(),
                                        2,
                                    ),
                                }
                            ]
                        ),
                    ],
                    ignore_index=True,
                )
            )
        )

        return detailed_credit_note

    def get_condensed_credit_note(
        self, start_date: date, end_date: date
    ):
        """
        Get condensed credit note data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with condensed credit note data
        """
        detailed_credit_note = self.get_detailed_credit_note(
            start_date,
            end_date,
        )

        sum_df = detailed_credit_note.groupby(
            "Task Reference",
            as_index=False,
        ).agg(
            {
                "Gross CN (Unit)": "sum",
                "CN Tax Code": "sum",
                "CN Tax Rate": "sum",
                "Net CN (Unit)": "sum",
                "Net CN (Total)": "sum",
            }
        )

        condensed_credit_note = (
            detailed_credit_note.drop(columns=[
                "task_id", 
                "note_ref",
                "e-invoice type",
                "is_consolidated",
                "jomeinvoice_failure_reason",
                "jomeinvoice_rejected_reason",
                "lhdn_document_long_id",
                "lhdn_submission_id",
                "validated",
                "Quantity",
                "Name",
                "SKU",
                "Type",
                "UOM",
                ])
            .drop_duplicates(subset=["Task Reference"])
            .merge(sum_df, on="Task Reference")
        )

        return condensed_credit_note
    
    # data only starting on March debit_note_requirement
    def get_detailed_debit_note(
        self, start_date: date, end_date: date
    ):
        """
        Get detailed Debit Note list data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with Debit Note list data
        """
        sales_debitnotedetail = self.get_table("sales_debitnotedetail")
        task_df = self.get_task_df_by_posting_date(
            "Debit Note", start_date, end_date
        )

        core_taskrequirement = self.get_table("core_taskrequirement")
        sales_debitnoterequirement = self.get_table(
            "sales_debitnoterequirement"
        )

        detailed_debit_note = (
            task_df.loc[lambda x: x["task_category"] == "SAL"]
            .loc[lambda x: x["task_type"] == "Debit Note"]
            .loc[lambda x: x["Site"] == self.site_name_str]
            .merge(
                sales_debitnotedetail,
                left_on="task_id",
                right_on="debit_note_task_id",
            )
            .drop(
                columns=[
                    "Posting Date",
                    "id",
                    "invoice_task_id",
                    "debit_note_task_id",
                    "jomeinvoice_uuid",
                    "lhdn_document_uuid",
                    "time_validated",
                ]
            )
            .merge(
                core_taskrequirement,
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .query('status != "CNC"')  # filter out CNC rows
            .drop(columns=["location_id"])
            .rename(
                columns={
                    "id": "requirement_id",
                    "status": "Requirement Status",
                    "quantity": "Quantity",
                }
            )
            .merge(
                self.simplified_core_item,
                how="left",
                left_on="item_id",
                right_on="id"
            )
            .drop(columns=["item_id", "id", "Company"])
            .merge(
                sales_debitnoterequirement,
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .drop(
                columns=[
                    "id",
                    "requirement_id",
                    # "general_ledger_account_id", xde
                    # "returned", xde
                    "exemption_certificate_id",
                    "remark",
                ]
            )
            .rename(
                columns={
                    "unit_price": "Gross DN (Unit)",
                    "remark": "Requirement Description",
                }
            )
            .merge(
                self.simplified_core_salesservicetax,
                how="left",
                left_on="sst_id",
                right_on="id",
            )
            .drop(columns=["sst_id", "id"])
            .rename(
                columns={
                    "Tax Code": "DN Tax Code",
                    "Tax Rate": "DN Tax Rate"
                }
            )
            .fillna(
                {
                    "Gross DN (Unit)": 0,
                    "DN Tax Code": "",
                    "DN Tax Rate": 0,
                }
            )
            .assign(
                unit_dn=lambda line: line["Gross DN (Unit)"]
                * (1 + line["DN Tax Rate"] / 100),
                total_dn=lambda line: line["unit_dn"] * line["Quantity"],
            )
            .rename(
                columns={
                    "unit_dn": "Net DN (Unit)",
                    "total_dn": "Net DN (Total)",
                    "task_ref": "Task Reference",
                    "task_remark": "Task Remark",
                    "task_description": "Description",
                    "task_type": "Task Type",
                    "issuance_date": "Issuance Date",
                    "e_invoice_type": "e-invoice type",
                }
            )
            .drop(columns=["task_category"])
            .pipe(
                lambda df: pd.concat(
                    [
                        df,
                        pd.DataFrame(
                            [
                                {
                                    df.columns[0]: "Grand Total",
                                    "Net DN (Total)": round(
                                        pd.to_numeric(df["Net DN (Total)"], errors="coerce")
                                        .fillna(0)
                                        .sum(),
                                        2,
                                    ),
                                }
                            ]
                        ),
                    ],
                    ignore_index=True,
                )
            )
        )

        return detailed_debit_note
    

    def get_condensed_debit_note(
        self, start_date: date, end_date: date
    ):
        """
        Get condensed debit note data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with condensed debit note data
        """
        detailed_debit_note = self.get_detailed_debit_note(
            start_date,
            end_date,
        )

        sum_df = detailed_debit_note.groupby(
            "Task Reference",
            as_index=False,
        ).agg(
            {
                "Gross DN (Unit)": "sum",
                "DN Tax Code": "sum",
                "DN Tax Rate": "sum",
                "Net DN (Unit)": "sum",
                "Net DN (Total)": "sum",
            }
        )

        condensed_debit_note = (
            detailed_debit_note.drop(columns=[
                "task_id", 
                "note_ref",
                "e-invoice type",
                "is_consolidated",
                "jomeinvoice_failure_reason",
                "jomeinvoice_rejected_reason",
                "lhdn_document_long_id",
                "lhdn_submission_id",
                "validated",
                "Quantity",
                "Name",
                "SKU",
                "Type",
                "UOM",
                ])
            .drop_duplicates(subset=["Task Reference"])
            .merge(sum_df, on="Task Reference")
        )

        return condensed_debit_note
    
    def get_sales_by_salesperson(self, start_date: date, end_date: date):
        """
        Get sales data grouped by SKU.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with sales data grouped by SKU
        """
        detailed_sales_invoice_master = self.get_detailed_sales_invoice_master(
            start_date,
            end_date,
        )

        # Ensure numeric types
        for col in ["Quantity", "Gross Price (Unit)", "unit_cost"]:
            detailed_sales_invoice_master[col] = pd.to_numeric(
                detailed_sales_invoice_master[col], errors="coerce"
            )

        # Calculate prices and totals
        sales_by_salesperson = (
            detailed_sales_invoice_master
            .assign(
                total_price=lambda line: (
                    line["Quantity"] * line["Gross Price (Unit)"]
                )
            )
            .assign(
                unit_cost=lambda df: df["unit_cost"].fillna(0)
            )
            .assign(
                total_cost=lambda df: df["Quantity"] * df["unit_cost"]
            )
            .assign(
                unit_margin=lambda df: df["Gross Price (Unit)"] - df["unit_cost"]
            )
            .assign(
                total_margin=lambda df: df["unit_margin"] * df["Quantity"]
            )
            .rename(
                columns={
                    "total_price": "Selling Price",
                    # "net_unit_price": "Net Price (Unit)",
                    "total_cost": "Cost Price",
                    "total_margin": "Margin",
                }
            )
        )

        sales_by_salesperson = (
            sales_by_salesperson.groupby(["Salesperson"])
            .agg({
                "Selling Price": "sum",
                "Cost Price":"sum",
                "Margin": "sum"})
            .reset_index()  
        )       

        # Process sales by SKU using the appropriate client processor
        processed_df = processor_registry.call_processor_method(
            'process_df_by_salesperson',
            self,
            sales_by_salesperson
        )
        
        # If no processor is found or it doesn't have the method,
        # use the original dataframe
        if processed_df is None:
            return sales_by_salesperson
            
        return processed_df
    
    def get_sst_report(self, start_date: date, end_date: date) -> pd.DataFrame:
        """
        Generate sales summary report from detailed sales invoice data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
        
        Returns:
            DataFrame: Summary with key sales metrics
        """
        # Get the detailed invoice data
        detailed_df = self.get_detailed_sales_invoice_master(start_date, end_date)

        # Convert posting date just in case it's string
        detailed_df["Posting Date"] = pd.to_datetime(detailed_df["Posting Date"])

        # Group by key fields and summarize the numbers
        summary_df = (
            detailed_df
            .groupby([
                "Posting Date", 
                "Reference", 
                "SO Reference", 
                "Customer",
                "Name",
                "SKU",
                "Tax Code",
                "Tax Rate",
                # "Site"
            ], as_index=False)
            .agg({
                "Quantity": "sum",
                "Subtotal": "sum",
                "Tax (Total)": "sum",
                "Net Total": "sum"
            })
            .rename(columns={
                "Quantity": "Total Quantity",
                "Subtotal": "Gross Amount",
                "Tax (Total)": "Tax Amount",
                "Net Total": "Net Total",
                "Tax Rate": "Tax Rate (%)"
            })
            .sort_values(by="Posting Date")
        )

        return summary_df
    
    def superset_sales_invoice_weekly(self):

        # Define date range (Weekly)
        end_date = date.today()
        start_date = end_date - timedelta(days=7)

        # Fetch data
        superset_sales_invoice = self.get_detailed_sales_invoice_master(start_date, end_date)
        # Convert posting_date to proper date format
        if "Posting Date" in superset_sales_invoice.columns:
            superset_sales_invoice["Posting Date"] = pd.to_datetime(
                superset_sales_invoice["Posting Date"], format="%d-%m-%Y", errors="coerce"
            ).dt.date

        # Upload to SQL
        reporting_engine = create_engine(
            "postgresql+psycopg2://postgres:jh1jdXWh4ou6EburOoyFa6mhlg9uPEHVtGtjmQcQRVEpV3qUgzpqMVoBXmhvVsMs@54.251.131.232:5432/myttem-analytics-db"
        )
        
        superset_sales_invoice.to_sql("superset_sales_invoice_weekly", reporting_engine, if_exists="replace", index=False)
        return superset_sales_invoice
    
    def superset_sales_invoice_monthly(self):

        # Define date range (Monthly)
        end_date = date.today()
        start_date = end_date - timedelta(days=30)

        # Fetch data
        superset_sales_invoice = self.get_detailed_sales_invoice_master(start_date, end_date)
        # Convert posting_date to proper date format
        if "Posting Date" in superset_sales_invoice.columns:
            superset_sales_invoice["Posting Date"] = pd.to_datetime(
                superset_sales_invoice["Posting Date"], format="%d-%m-%Y", errors="coerce"
            ).dt.date

        # Upload to SQL
        reporting_engine = create_engine(
            "postgresql+psycopg2://postgres:jh1jdXWh4ou6EburOoyFa6mhlg9uPEHVtGtjmQcQRVEpV3qUgzpqMVoBXmhvVsMs@54.251.131.232:5432/myttem-analytics-db"
        )
        
        superset_sales_invoice.to_sql("superset_sales_invoice_monthly", reporting_engine, if_exists="replace", index=False)
        return superset_sales_invoice
    
    def superset_sales_order_weekly(self):

        # Define date range (Weekly)
        end_date = date.today()
        start_date = end_date - timedelta(days=7)

        # Fetch data
        superset_sales_order = self.get_detailed_sales_order_master(start_date, end_date)
        # Convert posting_date to proper date format
        if "Posting Date" in superset_sales_order.columns:
            superset_sales_order["Posting Date"] = pd.to_datetime(
                superset_sales_order["Posting Date"], format="%d-%m-%Y", errors="coerce"
            ).dt.date

        # Upload to SQL
        reporting_engine = create_engine(
            "postgresql+psycopg2://postgres:jh1jdXWh4ou6EburOoyFa6mhlg9uPEHVtGtjmQcQRVEpV3qUgzpqMVoBXmhvVsMs@54.251.131.232:5432/myttem-analytics-db"
        )

        superset_sales_order.to_sql("superset_sales_order_weekly", reporting_engine, if_exists="replace", index=False)
        return superset_sales_order
    
    def superset_sales_order_monthly(self):

        # Define date range (Monthly)
        end_date = date.today()
        start_date = end_date - timedelta(days=30)

        # Fetch data
        superset_sales_order = self.get_detailed_sales_order_master(start_date, end_date)
        # Convert posting_date to proper date format
        if "Posting Date" in superset_sales_order.columns:
            superset_sales_order["Posting Date"] = pd.to_datetime(
                superset_sales_order["Posting Date"], format="%d-%m-%Y", errors="coerce"
            ).dt.date

        # Upload to SQL
        reporting_engine = create_engine(
            "postgresql+psycopg2://postgres:jh1jdXWh4ou6EburOoyFa6mhlg9uPEHVtGtjmQcQRVEpV3qUgzpqMVoBXmhvVsMs@54.251.131.232:5432/myttem-analytics-db"
        )

        superset_sales_order.to_sql("superset_sales_order_monthly", reporting_engine, if_exists="replace", index=False)
        return superset_sales_order
    
    def superset_credit_note_weekly(self):

        # Define date range (Weekly)
        end_date = date.today()
        start_date = end_date - timedelta(days=7)

        # Fetch data
        superset_credit_note = self.get_detailed_credit_note(start_date, end_date)
        # Convert posting_date to proper date format
        if "Issuance Date" in superset_credit_note.columns:
            superset_credit_note["Issuance Date"] = pd.to_datetime(
                superset_credit_note["Issuance Date"], format="%d-%m-%Y", errors="coerce"
            ).dt.date

        # Upload to SQL
        reporting_engine = create_engine(
            "postgresql+psycopg2://postgres:jh1jdXWh4ou6EburOoyFa6mhlg9uPEHVtGtjmQcQRVEpV3qUgzpqMVoBXmhvVsMs@54.251.131.232:5432/myttem-analytics-db"
        )

        superset_credit_note.to_sql("superset_credit_note_weekly", reporting_engine, if_exists="replace", index=False)
        return superset_credit_note
    
    def superset_credit_note_monthly(self):
        # Define date range (Monthly)
        end_date = date.today()
        start_date = end_date - timedelta(days=30)

        # Fetch data
        superset_credit_note = self.get_detailed_credit_note(start_date, end_date)
        # Convert issuance_date to proper date format
        if "Issuance Date" in superset_credit_note.columns:
            superset_credit_note["Issuance Date"] = pd.to_datetime(
                superset_credit_note["Issuance Date"], format="%d-%m-%Y", errors="coerce"
            ).dt.date

        # Upload to SQL
        reporting_engine = create_engine(
            "postgresql+psycopg2://postgres:jh1jdXWh4ou6EburOoyFa6mhlg9uPEHVtGtjmQcQRVEpV3qUgzpqMVoBXmhvVsMs@54.251.131.232:5432/myttem-analytics-db"
        )

        superset_credit_note.to_sql("superset_credit_note_monthly", reporting_engine, if_exists="replace", index=False)
        return superset_credit_note

    def superset_debit_note_weekly(self):

        # Define date range (Weekly)
        end_date = date.today()
        start_date = end_date - timedelta(days=7)

        # Fetch data
        superset_debit_note = self.get_detailed_debit_note(start_date, end_date)
        # Convert posting_date to proper date format
        if "Issuance Date" in superset_debit_note.columns:
            superset_debit_note["Issuance Date"] = pd.to_datetime(
                superset_debit_note["Issuance Date"], format="%d-%m-%Y", errors="coerce"
            ).dt.date

        # Upload to SQL
        reporting_engine = create_engine(
            "postgresql+psycopg2://postgres:jh1jdXWh4ou6EburOoyFa6mhlg9uPEHVtGtjmQcQRVEpV3qUgzpqMVoBXmhvVsMs@54.251.131.232:5432/myttem-analytics-db"
        )

        superset_debit_note.to_sql("superset_debit_note_weekly", reporting_engine, if_exists="replace", index=False)
        return superset_debit_note
    
    def superset_debit_note_monthly(self):
        # Define date range (Monthly)
        end_date = date.today()
        start_date = end_date - timedelta(days=30)

        # Fetch data
        superset_debit_note = self.get_detailed_debit_note(start_date, end_date)
        # Convert issuance_date to proper date format
        if "Issuance Date" in superset_debit_note.columns:
            superset_debit_note["Issuance Date"] = pd.to_datetime(
                superset_debit_note["Issuance Date"], format="%d-%m-%Y", errors="coerce"
            ).dt.date

        # Upload to SQL
        reporting_engine = create_engine(
            "postgresql+psycopg2://postgres:jh1jdXWh4ou6EburOoyFa6mhlg9uPEHVtGtjmQcQRVEpV3qUgzpqMVoBXmhvVsMs@54.251.131.232:5432/myttem-analytics-db"
        )

        superset_debit_note.to_sql("superset_debit_note_monthly", reporting_engine, if_exists="replace", index=False)
        return superset_debit_note
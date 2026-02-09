"""
Alleviate processor implementation.

Implements the ClientProcessor interface for Alleviate-specific processing.
"""

from dataclasses import dataclass
from typing import Any
from typing import Optional
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from typing import Sequence
from datetime import datetime, date

import polars as pl
import numpy as np

from app.processor.base import ClientProcessor

@dataclass
class AlleviateProcessor(ClientProcessor):
    """Processor for Alleviate."""
    
    def is_applicable(self) -> bool:
        return (
            self.db_table_manager.site_name_str == "Alleviate"
            or self.db_table_manager.company_name_str == "Alleviate"
        )
    
    def process_task_df(
        self,
        df: pl.DataFrame,
        task_type: str,
    ) -> pl.DataFrame:
        """
        Polars pass-through for task dataframe.
        """
        return df


    def process_task_transactions(
        self,
        df: pl.DataFrame,
        task_type: str,
        start_date: Any,
        end_date: Any,
    ) -> pl.DataFrame:
        """
        Polars pass-through for task transactions.
        """
        return df

    def get_simplified_patient_data(self) -> pl.DataFrame:
        clinic_patient = self.db_table_manager.get_table("clinic_patient")
        sales_customer = self.db_table_manager.get_table("sales_customer")

        # ---- patient → customer (INNER) ----
        df = (
            clinic_patient
            .join(
                sales_customer.select([
                    pl.col("id").alias("customer_id"),
                    pl.col("name"),
                ]),
                on="customer_id",
                how="inner",
            )
            .rename({"id": "patient_id"})
        )

        # ---- credit owner resolution ----
        credit_owner = (
            clinic_patient
            .select([
                pl.col("id").alias("credit_owner_id"),
                "customer_id",
            ])
            .join(
                sales_customer.select([
                    pl.col("id").alias("customer_id"),
                    pl.col("name").alias("credit_owner"),
                ]),
                on="customer_id",
                how="left",
            )
            .select(["credit_owner_id", "credit_owner"])
        )

        df = df.join(
            credit_owner,
            on="credit_owner_id",
            how="left",
        )

        # ---- Patient Credit Owner Name (fallback logic) ----
        df = df.with_columns(
            pl.when(
                pl.col("credit_owner").is_not_null()
                & (pl.col("credit_owner") != "")
            )
            .then(pl.col("credit_owner"))
            .otherwise(pl.col("name"))
            .alias("Patient Credit Owner Name")
        )

        return df

    def get_simplified_requirement_item(self) -> pl.DataFrame:
        task_req = self.db_table_manager.get_table("core_taskrequirement")
        task_req = task_req.select([
            pl.col("id").alias("requirement_ID"),
            "task_id",
            pl.col("quantity").alias("Requirement Quantity"),
            pl.col("item_id").alias("ITEM_ID"),
        ])

        item = self.db_table_manager.get_table("core_item").select([
            pl.col("id").alias("ITEM_ID"),
            pl.col("name").alias("item_name"),
            pl.col("sku").alias("SKU"),
        ])

        invoice_req = self.db_table_manager.get_table("sales_invoicerequirement").select([
            pl.col("requirement_id").alias("requirement_ID"),
            "unit_price",
            "remark",
        ])

        df = (
            task_req
            .join(item, on="ITEM_ID", how="inner")
            .join(invoice_req, on="requirement_ID", how="inner")
            .with_columns(
                (pl.col("Requirement Quantity") * pl.col("unit_price"))
                .alias("Session Amount (RM)")
            )
        )

        # ---- collapse per task_id ----
        df = (
            df
            .group_by("task_id")
            .agg([
                pl.col("ITEM_ID")
                .cast(pl.Utf8)
                .unique(maintain_order=True)
                .arr.join(", ")
                .alias("ITEM_ID"),

                pl.col("item_name")
                .cast(pl.Utf8)
                .unique(maintain_order=True)
                .arr.join(", ")
                .alias("item_name"),

                pl.col("SKU")
                .cast(pl.Utf8)
                .unique(maintain_order=True)
                .arr.join(", ")
                .alias("SKU"),

                pl.col("requirement_ID")
                .cast(pl.Utf8)
                .unique(maintain_order=True)
                .arr.join(", ")
                .alias("requirement_ID"),

                pl.col("Requirement Quantity").sum(),

                pl.col("Session Amount (RM)").sum(),

                pl.col("unit_price").sum().alias("unit_price"),

                pl.col("remark").first(),
            ])
        )

        return df

    def get_single_simplified_requirement_item(self) -> pl.DataFrame:
        """
        Get task requirement merged with item + invoice requirement.
        (Keeps row-level granularity; sorted for readability.)
        """

        task_req = (
            self.db_table_manager
            .get_table("core_taskrequirement")
            .select([
                pl.col("id").alias("requirement_ID"),
                "task_id",
                pl.col("quantity").alias("Requirement Quantity"),
                pl.col("item_id").alias("ITEM_ID"),
            ])
        )

        item = (
            self.db_table_manager
            .get_table("core_item")
            .select([
                pl.col("id").alias("ITEM_ID"),
                pl.col("name").alias("item_name"),
                pl.col("sku").alias("SKU"),
            ])
        )

        inv_req = (
            self.db_table_manager
            .get_table("sales_invoicerequirement")
            .select([
                pl.col("requirement_id").alias("requirement_ID"),
                "unit_price",
                "remark",
            ])
        )

        df = (
            task_req
            .join(item, on="ITEM_ID", how="inner")
            .join(inv_req, on="requirement_ID", how="inner")
            .with_columns(
                (
                    pl.col("Requirement Quantity") * pl.col("unit_price")
                ).alias("Amount by Item (RM)")
            )
            .sort([
                "task_id",
                "item_name",
                "SKU",
                "requirement_ID",
            ])
        )

        return df


    def get_alleviate_sales_order_invoices(
        self,
        start_date,
        end_date,
    ) -> pl.DataFrame:
        """
        Polars refactor of get_alleviate_sales_order_invoices
        """

        # ---- base tables (already refactored upstream) ----
        patient_data = self.get_simplified_patient_data()

        sales_salesorderdetail =self.db_table_manager.get_table("sales_salesorderdetail").select([
            "customer_id",
            "posting_date",
            "task_id",
        ])

        core_task = self.db_table_manager.get_table("core_task").select([
            pl.col("id").alias("task_id"),
            "type_id",
            "created_date",
        ])

        core_tasktype = self.db_table_manager.get_table("core_tasktype").select([
            pl.col("id").alias("type_id"),
            pl.col("name").alias("Invoice Type"),
        ])

        sales_salesorderinvoicetasklink = self.db_table_manager.get_table("sales_salesorderinvoicetasklink").select([
            "sales_order_task_id",
            "invoice_task_id",
        ])

        sales_invoice_detail = self.db_table_manager.get_table("sales_invoicedetail").select([
            pl.col("id").alias("id_invoice_detail"),
            pl.col("task_id").alias("invoice_task_id"),
            "posting_date",
        ])

        sales_invoice_payment = self.db_table_manager.get_table("sales_invoicepayment").select([
            "task_id",
            pl.col("amount").alias("Amount (RM)"),
            pl.col("date").alias("Payment Date"),
            pl.col("payment_method").alias("Payment Method"),
        ])

        core_task_ref = self.db_table_manager.get_table("core_task").select([
            pl.col("id").alias("task_id"),
            pl.col("ref").alias("Invoice Reference"),
            "remark",
        ])

        # ---- patient base ----
        df = patient_data.select([
            "first_name",
            "customer_id",
            pl.col("name").alias("Patient Name"),
            "primary_physician_id",
            "credit_owner_id",
            "patient_id",
            "credit_owner",
            "Patient Credit Owner Name",
        ])

        # ---- sales order → task ----
        df = (
            df
            .join(
                sales_salesorderdetail,
                on="customer_id",
                how="left",
            )
            .join(
                core_task,
                on="task_id",
                how="left",
            )
            .drop(["first_name", "customer_id"])
        )

        # ---- task type ----
        df = (
            df
            .join(
                core_tasktype,
                on="type_id",
                how="left",
            )
            .drop("type_id")
        )

        # ---- link invoice task ----
        df = (
            df
            .join(
                sales_salesorderinvoicetasklink,
                left_on="task_id",
                right_on="sales_order_task_id",
                how="left",
            )
            .drop(["sales_order_task_id"], strict=False)
        )
        print(df.columns)

        # ---- invoice detail ----
        df = (
            df
            .join(
                sales_invoice_detail,
                left_on="invoice_task_id",
                right_on="invoice_task_id",
                how="left",
            )
            .drop(["invoice_task_id"])
            .rename({"posting_date": "Posting Date"})
        )

        # ---- date filtering (matches pandas .pipe logic) ----
        if start_date:
            df = df.filter(
                pl.col("Posting Date")
                .cast(pl.Date, strict=False)
                >= pl.lit(start_date)
            )

        if end_date:
            df = df.filter(
                pl.col("Posting Date")
                .cast(pl.Date, strict=False)
                <= pl.lit(end_date)
            )

        # ---- payment (INNER JOIN – important) ----
        df = df.join(
            sales_invoice_payment,
            on="task_id",
            how="inner",
        )

        # ---- invoice reference + remark ----
        df = (
            df
            .join(
                core_task_ref,
                on="task_id",
                how="left",
            )
            .rename({"remark": "Remark"})
        )

        # ---- final projection (EXACT column parity) ----
        df = df.select([
            "Posting Date",
            "created_date",
            "Invoice Reference",
            "Patient Name",
            "Patient Credit Owner Name",
            "Payment Date",
            "Payment Method",
            "Remark",
            "Amount (RM)",
            "primary_physician_id",
            "task_id",
            "id_invoice_detail",
            "credit_owner_id",
            "patient_id",
            "credit_owner",
        ])

        return df
    
    def get_alleviate_direct_invoices(
        self,
        start_date,
        end_date,
    ) -> pl.DataFrame:
        """
        Polars refactor of get_alleviate_direct_invoices
        """

        # ---- base tables ----
        patient_data = self.get_simplified_patient_data()

        sales_invoice_detail = self.db_table_manager.get_table("sales_invoicedetail").select([
            pl.col("id").alias("id_invoice_detail"),
            "customer_id",
            "posting_date",
            "task_id",
        ])

        core_task = self.db_table_manager.get_table("core_task").select([
            pl.col("id").alias("task_id"),
            "type_id",
            "ref",
            "remark",
            "created_date",
        ])

        core_tasktype = self.db_table_manager.get_table("core_tasktype").select([
            pl.col("id").alias("type_id"),
            pl.col("name").alias("Invoice Type"),
        ])

        sales_invoice_payment = self.db_table_manager.get_table("sales_invoicepayment").select([
            "task_id",
            pl.col("amount").alias("Amount (RM)"),
            pl.col("date").alias("Payment Date"),
            pl.col("payment_method").alias("Payment Method"),
        ])

        # ---- patient base ----
        df = patient_data.select([
            "first_name",
            "customer_id",
            pl.col("name").alias("Patient Name"),
            "primary_physician_id",
            "credit_owner_id",
            "patient_id",
            "credit_owner",
            "Patient Credit Owner Name",
        ])

        # ---- invoice detail ----
        df = (
            df
            .join(
                sales_invoice_detail,
                on="customer_id",
                how="left",
            )
            .join(
                core_task,
                on="task_id",
                how="left",
            )
            .drop(["first_name", "customer_id"])
        )

        # ---- invoice type ----
        df = (
            df
            .join(
                core_tasktype,
                on="type_id",
                how="left",
            )
            .drop("type_id")
        )

        # ---- date filtering (posting_date) ----
        if start_date:
            df = df.filter(
                pl.col("posting_date")
                .cast(pl.Date, strict=False)
                >= pl.lit(start_date)
            )

        if end_date:
            df = df.filter(
                pl.col("posting_date")
                .cast(pl.Date, strict=False)
                <= pl.lit(end_date)
            )

        # ---- payment (INNER JOIN) ----
        df = df.join(
            sales_invoice_payment,
            on="task_id",
            how="inner",
        )

        # ---- renames & replacements ----
        df = (
            df
            .rename({
                "posting_date": "Posting Date",
                "ref": "Invoice Reference",
                "remark": "Remark",
            })
            .with_columns(
                pl.when(pl.col("Invoice Type") == "Invoice")
                .then(pl.lit("Direct Invoice"))
                .otherwise(pl.col("Invoice Type"))
                .alias("Invoice Type")
            )
        )

        # ---- final projection (EXACT parity with Pandas) ----
        df = df.select([
            "Posting Date",
            "created_date",
            "Invoice Reference",
            "Patient Name",
            "Patient Credit Owner Name",
            "Payment Date",
            "Payment Method",
            "Remark",
            "Amount (RM)",
            "primary_physician_id",
            "task_id",
            "id_invoice_detail",
            "credit_owner_id",
            "patient_id",
            "credit_owner",
        ])

        return df
    
    def get_merged_invoice(
        self,
        start_date,
        end_date,
    ) -> pl.DataFrame:
        """
        Polars refactor of get_merged_invoice
        """

        # ---- upstream (already Polars) ----
        direct = self.get_alleviate_direct_invoices(start_date, end_date)
        indirect = self.get_alleviate_sales_order_invoices(start_date, end_date)

        # ---- outer join on task_id ----
        df = direct.join(
            indirect,
            on="task_id",
            how="outer",
            suffix="_y",   # keep direct as primary
        )

        # ---- columns to coalesce (everything except task_id) ----
        base_cols = [c for c in direct.columns if c != "task_id"]

        # ---- combine_first → pl.coalesce ----
        df = df.with_columns([
            pl.coalesce([
                pl.col(c),
                pl.col(f"{c}_y"),
            ]).alias(c)
            for c in base_cols
        ])

        # ---- drop right-side duplicates ----
        df = df.drop([f"{c}_y" for c in base_cols if f"{c}_y" in df.columns])

        return df
    
    def get_patient_credit_transaction_simplified(self,):
        
        credit_transaction = self.db_table_manager.get_table("clinic_patientcredittransaction")
        patient_transaction = (
                credit_transaction.sort_values(['patient_id', 'id'])
                .assign(
                    paid_balance_before=lambda x:
                        x.groupby('patient_id')['paid_balance_after'].shift(1).fillna(0),
                    free_balance_before=lambda x:
                        x.groupby('patient_id')['free_balance_after'].shift(1).fillna(0),
                     # New columns: 2 steps before
                    paid_balance_before_x2=lambda x:
                        x.groupby('patient_id')['paid_balance_after'].shift(2).fillna(0),
                    free_balance_before_x2=lambda x:
                        x.groupby('patient_id')['free_balance_after'].shift(2).fillna(0)         
                )
            )
        return patient_transaction
    

    def get_all_invoices_master(
        self,
        start_date,
        end_date,
    ) -> pl.DataFrame:
        """
        Polars refactor of get_all_invoices_master
        Safe against duplicate columns & missing-column drops.
        """

        # ---- upstream: already Polars ----
        merged_invoices = self.get_merged_invoice(start_date, end_date)

        clinic_staff = self.db_table_manager.get_table("clinic_staff").select([
            pl.col("id").alias("staff_id"),
            "first_name",
            "last_name",
        ])

        credit_transaction = self.db_table_manager.get_table("clinic_patientcredittransaction")

        # ------------------------------------------------------------------
        # Therapist join
        # ------------------------------------------------------------------
        df = (
            merged_invoices
            .join(
                clinic_staff,
                left_on="primary_physician_id",
                right_on="staff_id",
                how="left",
            )
            .with_columns(
                (
                    pl.col("first_name").fill_null("") +
                    pl.lit(" ") +
                    pl.col("last_name").fill_null("")
                )
                .str.strip_chars()
                .alias("Therapist")
            )
        )

        # Explicit drop (only if present)
        df = df.drop([
            c for c in [
                "first_name",
                "last_name",
                "staff_id",
                "primary_physician_id",
                "Remark",
            ]
            if c in df.columns
        ])

        # ------------------------------------------------------------------
        # Credit transaction join (filtered FIRST, then selected)
        # ------------------------------------------------------------------
        credit_tx = (
            credit_transaction
            .filter(pl.col("related_invoice_id").is_not_null())
            .select([
                pl.col("id").alias("id_credit_transaction"),
                "related_invoice_id",
                "related_purchase_id",
                "created_at",
                pl.col("transaction_type").alias("Transaction Type"),
                pl.col("amount").alias("Transaction Amount"),
                pl.col("balance_after").alias("Credit Balance"),
                pl.col("notes").alias("Transaction Notes"),
                pl.col("free_balance_after").alias("Free Credit Balance"),
                pl.col("paid_balance_after").alias("Paid Credit Balance"),
                pl.col("free_credits_used").alias("Free Credit Usage"),
                pl.col("paid_credits_used").alias("Paid Credit Usage"),
            ])
        )

        df = df.join(
            credit_tx,
            left_on="id_invoice_detail",
            right_on="related_invoice_id",
            how="left",
        )

        # Drop join key safely
        if "related_invoice_id" in df.columns:
            df = df.drop("related_invoice_id")

        # ------------------------------------------------------------------
        # Numeric coercion (pd.to_numeric(errors="coerce").fillna(0))
        # ------------------------------------------------------------------
        numeric_cols = [
            "Free Credit Balance",
            "Free Credit Usage",
            "Paid Credit Balance",
            "Paid Credit Usage",
        ]

        df = df.with_columns([
            pl.col(c)
            .cast(pl.Float64, strict=False)
            .fill_null(0)
            .alias(c)
            for c in numeric_cols
            if c in df.columns
        ])

        return df
    

    def get_all_invoices_grouped_master(
        self,
        start_date,
        end_date,
    ) -> pl.DataFrame:

        grouped_invoice = (
            self.get_all_invoices_master(start_date, end_date)
            # sort first so first / last are deterministic
            .sort("id_credit_transaction")
            .group_by("task_id")
            .agg([
                pl.col("id_credit_transaction").first(),
                # pl.col("related_invoice_id").first(),
                pl.col("Payment Date").first(),
                pl.col("Invoice Reference").first(),
                pl.col("patient_id").first(),
                pl.col("credit_owner").first(),
                pl.col("credit_owner_id").first(),
                pl.col("Patient Credit Owner Name").first(),
                pl.col("Patient Name").first(),
                pl.col("Therapist").first(),
                pl.col("Payment Method").first(),

                # balances → take LAST
                pl.col("Paid Credit Balance").last(),
                pl.col("Free Credit Balance").last(),

                # usage → SUM
                pl.col("Paid Credit Usage").sum(),
                pl.col("Free Credit Usage").sum(),
            ])
        )

        return grouped_invoice

    
    def get_all_invoices_task_requirement(
            self,
            start_date,
            end_date
        ):
        """
        Get all types of invoices data by item with therapist info.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with detailed sales invoice data
        """
        history_start = date(2000, 1, 1)
        credit_payment_methods = ["CREDIT", "CREDIT_DEBIT", "TRANSFER", "DEBIT", "CASH"]
        invoice_master = self.get_all_invoices_grouped_master(history_start, end_date)
        core_taskrequirement_item = self.get_simplified_requirement_item()
        
        invoices_item = (
            invoice_master
            .merge(
                core_taskrequirement_item,
                left_on="task_id",
                right_on="task_id",
                how="left"
            )
            # .drop_duplicates(subset=["requirement_ID"])   # keep distinct requirement_id
            .assign(
                session_type=lambda df: df["item_name"]
                    .astype(str)
                    .apply(
                        lambda x: (
                            "Single Visit"
                            if "(Single Visit)" in x
                            else "Credit Tier"
                            if any(
                                k in x.lower()
                                for k in ["tier", "single credit", "free credit"]
                            )
                            else "Others"
                        )
                    )
            )
            .assign(
                **{
                    "Official Receipt Amount (RM)": lambda d: d.apply(
                        lambda row:
                            row["Session Amount (RM)"]
                            if (row["Session Amount (RM)"] > 0 and row["Payment Method"] in credit_payment_methods)
                            else 0,
                        axis=1,
                    )
                }
            )
            .assign(
            **{
                # "Collection in RM": lambda d: d.apply(
                #     lambda row:
                #         row["Paid Credit Usage"] # when System Credit is used
                #         if str(row["Payment Method"]).strip() == "SYSTEM_CREDIT"
                #         else row["Official Receipt Amount (RM)"],        
                #     axis=1,
                # ),
                    "Free Credit (Complementary)": lambda d: d["Free Credit Usage"].where(d["Free Credit Usage"] > 0, 0),
                }
            )
            .assign(
                **{
                    "Free Credit Usage": lambda d: d["Free Credit Usage"].apply(
                        lambda x: x if x < 0 else 0  # negative → abs, positive→0
                    )
                }
            )
            # Adjust Paid Credit Usage: - If +ve and was moved → 0, If -ve → convert to +ve
            .assign(
                **{
                    "Paid Credit Usage": lambda d: d["Paid Credit Usage"].apply(
                        lambda x: x if x < 0 else 0
                    )
                }
            )
            .assign(
                **{
                    "Acknowledgement of Service Amount": lambda d: d["Paid Credit Usage"].abs()
                    + d["Free Credit Usage"].abs(),
                    "Single Visit Receipt (RM)": lambda df: df.apply(
                        lambda row: row["Official Receipt Amount (RM)"]
                        if row["session_type"] in ["Single Visit", "Others"]
                        else 0,
                        axis=1,
                    ),
                    "Credit Tier Receipt (RM)": lambda df: df.apply(
                        lambda row: row["Official Receipt Amount (RM)"]
                        if row["session_type"] == "Credit Tier"
                        else 0,
                        axis=1,
                    ),
                    "Invoice Type": lambda d: d.apply(
                        lambda row: (
                            "Official Receipt (OR)"
                            if row["Official Receipt Amount (RM)"] != 0
                            else "Acknowledgement of Service (AOS)"
                            if row["Acknowledgement of Service Amount"] != 0
                            else "Free Credit"
                        ),
                        axis=1,
                    ),
                }
            )

            .sort_values("id_credit_transaction", ascending=True)
            .assign(
                    paid_balance_before=lambda x:
                        x.groupby('Patient Credit Owner Name')['Paid Credit Balance'].shift(1).fillna(0),
                    free_balance_before=lambda x:
                        x.groupby('Patient Credit Owner Name')['Free Credit Balance'].shift(1).fillna(0),
                     # New columns: 2 steps before
                    paid_balance_before_x2=lambda x:
                        x.groupby('Patient Credit Owner Name')['Paid Credit Balance'].shift(2).fillna(0),
                    free_balance_before_x2=lambda x:
                        x.groupby('Patient Credit Owner Name')['Free Credit Balance'].shift(2).fillna(0)         
                )
            .loc[
                lambda x: x['Payment Date'].between(start_date, end_date)
            ]
            .reset_index(drop=True)
        )

        return invoices_item  

    def get_all_invoices_by_item(
            self,
            start_date,
            end_date
        ):

        credit_payment_methods = ["CREDIT", "CREDIT_DEBIT", "TRANSFER", "DEBIT", "CASH"]
        invoice_item = (
            self.get_all_invoices_task_requirement(start_date, end_date)[[
                "id_credit_transaction",
                "related_invoice_id",
                "Payment Date",
                "Invoice Reference", 
                "Patient Name",
                "Therapist",
                "SKU",
                "item_name",
                "session_type",
                "Payment Method",
                "Invoice Type",
                "Official Receipt Amount (RM)",
                "Single Visit Receipt (RM)",
                "Credit Tier Receipt (RM)",
                "paid_balance_before",
                "free_balance_before", 
                "Acknowledgement of Service Amount",
                "Paid Credit Usage",
                "Free Credit Usage",
                # "Collection in RM",
                "Session Amount (RM)",
            ]]
            .rename(
                columns={
                    "paid_balance_before":"Paid Credit Balance", 
                    "free_balance_before":"Free Credit Balance",
                    "item_name":"Item Name",             
            })
            .sort_values("id_credit_transaction", ascending=True)  #need to sort by this for accurate data 
            .drop(
                columns=[
                    "related_invoice_id",
                    "id_credit_transaction",
                    "Session Amount (RM)",
                    "Item Name",
                    "session_type",
                ]
            )
            # .drop_duplicates(subset="Invoice Reference")
        )

        return invoice_item 

    def _total_only_item(self, df: pd.DataFrame) -> pd.DataFrame:

        required_cols = [
            "Official Receipt Amount (RM)",
            "Single Visit Receipt (RM)",
            "Credit Tier Receipt (RM)",
            "Acknowledgement of Service Amount",
            "Free Credit Usage",
            "Paid Credit Usage",
        ]
        # Ensure required columns exist
        for col in required_cols:
            if col not in df.columns:
                df[col] = pd.Series(dtype="float")

        # Coerce to numeric for reliable sums
        free_use = pd.to_numeric(df["Free Credit Usage"], errors="coerce")
        paid_use = pd.to_numeric(df["Paid Credit Usage"], errors="coerce")
        official_receipt = pd.to_numeric(df["Official Receipt Amount (RM)"], errors="coerce")
        single_visit =pd.to_numeric(df["Single Visit Receipt (RM)"], errors="coerce")
        credit_tier =pd.to_numeric(df["Credit Tier Receipt (RM)"], errors="coerce")
        acknowledgement_receipt = pd.to_numeric(df["Acknowledgement of Service Amount"], errors="coerce")
        # collection = pd.to_numeric(df["Collection in RM"], errors="coerce")

        total_free = free_use.sum(min_count=1)
        total_paid = paid_use.sum(min_count=1)
        total_official = official_receipt.sum(min_count=1)
        total_single = single_visit.sum(min_count=1)
        total_credit_tier = credit_tier.sum(min_count=1)
        total_acknowledgement = acknowledgement_receipt.sum(min_count=1)
        # total_collection = collection.sum(min_count=1)


        total_row = pd.DataFrame([{
            **{col: "" for col in df.columns
            if col not in required_cols},
            "Payment Method": "TOTAL",
            "Free Credit Usage": "" if pd.isna(total_free) else total_free,
            "Paid Credit Usage": "" if pd.isna(total_paid) else total_paid,
            "Official Receipt Amount (RM)": "" if pd.isna(total_official) else total_official,
            "Single Visit Receipt (RM)": "" if pd.isna(total_single) else total_single,
            "Credit Tier Receipt (RM)": "" if pd.isna(total_credit_tier) else total_credit_tier,
            "Acknowledgement of Service Amount": "" if pd.isna(total_acknowledgement) else total_acknowledgement,
            # "Collection in RM": "" if pd.isna(total_collection) else total_collection,
        }])

        total_row = total_row.reindex(columns=df.columns)

        return pd.concat([df, total_row], ignore_index=True)
    
    def get_all_invoices(self, start_date, end_date):
        df = self.get_all_invoices_by_item(start_date, end_date)
        return self._total_only_item(df)

    def get_all_invoices_credit(self, start_date, end_date):
        df = self.get_all_invoices_by_item(start_date, end_date)
        df = df[df["Payment Method"] == "SYSTEM_CREDIT"]
        return self._total_only_item(df)

    def get_all_invoices_noncredit(self, start_date, end_date):
        df = self.get_all_invoices_by_item(start_date, end_date)
        df = df[df["Payment Method"] != "SYSTEM_CREDIT"]
        return self._total_only_item(df)
    
    def _filter_by_patient_hierarchy(self, df: pd.DataFrame, patient_id: int) -> pd.DataFrame:
        """
        Returns a filtered dataframe keeping:
        - Selected patient
        - The patient's owner(s)
        - Other patients under those owner(s)
        - Dependants of the selected patient (if selected patient is an owner)
        """

        if patient_id is None:
            return df

        # 1. Selected patient(s)
        selected_ids = df.loc[df["patient_id"] == patient_id, "patient_id"].tolist()

        # 2. Owners of selected patient(s)
        owner_ids = (
            df.loc[df["patient_id"].isin(selected_ids), "credit_owner_id"]
            .dropna()
            .astype(int)
            .tolist()
        )

        # 3. Patients under those owners
        under_owner_ids = df.loc[df["credit_owner_id"].isin(owner_ids), "patient_id"].tolist()

        # 4. Dependants of selected patient(s) (if selected is owner)
        dependents_of_selected = df.loc[
            df["credit_owner_id"].isin(selected_ids), "patient_id"
        ].tolist()

        # 5. Combine everything
        all_ids = (
            set(selected_ids)
            | set(owner_ids)
            | set(under_owner_ids)
            | set(dependents_of_selected)
        )

        return df[df["patient_id"].isin(all_ids)]

    def get_alleviate_patient_ledger_base(
            self,
            start_date,
            end_date,
        ):
        """
        Get all patients ledger base df.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with detailed sales invoice data
        """
        patient  = self.get_simplified_patient_data()
        credit_transaction = self.db_table_manager.get_table("clinic_patientcredittransaction")
        merged_invoices = self.get_merged_invoice(start_date, end_date)

        patient_ledger_master= (
            patient[["patient_id", "name", "credit_owner"]]
                .rename(columns={
                            "created_on": "task_timestamp",
                            "name": "Patient Name",
                    })
                .merge(
                    credit_transaction[
                        [
                            "id",
                            "created_at",
                            "related_invoice_id",
                            "related_purchase_id",
                            "transaction_type",
                            "amount",
                            "balance_after",
                            "notes",
                            "free_balance_after",
                            "free_credits_used",
                            "paid_balance_after",
                            "paid_credits_used",
                            "patient_id",   # ← uncommented as requested
                        ]
                    ],
                    left_on="patient_id",
                    right_on="patient_id",
                    how="left",
                )
                .rename(
                    columns={
                        "id": "id_credit_transaction",
                        "created_at": "Posting Date",
                        "transaction_type": "Transaction Type",
                        "amount": "Transaction Amount",
                        "balance_after": "Credit Balance",
                        "notes": "Transaction Notes",
                        "free_balance_after": "Free Credit Balance",
                        "paid_balance_after": "Paid Credit Balance",
                        "free_credits_used": "Free Credit Usage",
                        "paid_credits_used": "Paid Credit Usage",            
                    }
                )
                .assign(
                    **{
                        col: (
                            lambda d, col=col: pd.to_numeric(d[col], errors="coerce").fillna(0)
                        )
                        for col in [
                            "Free Credit Balance",
                            "Free Credit Usage",
                            "Paid Credit Balance",
                            "Paid Credit Usage",
                        ]
                    }
                )
                .merge(
                    merged_invoices[
                        [
                            "task_id",
                            "id_invoice_detail",
                            "Invoice Reference",
                            # "Posting Date",
                            "Payment Date",
                            "Payment Method",
                            "patient_id",
                            "Patient Name",
                            # "credit_owner",
                            "credit_owner_id", 
                            "Patient Credit Owner Name"
                        ]
                    ].rename(
                        columns={
                            "patient_id": "invoice_patient_id",
                            "Patient Name": "invoice_patient_name",
                        }
                    ),
                    left_on="related_invoice_id",
                    right_on="id_invoice_detail",
                    how="left",
                )
                # .pipe(
                #     lambda d: d.loc[
                #         (d["Posting Date"] >= pd.Timestamp(start_date).tz_localize("UTC")) &
                #         (d["Posting Date"] <= pd.Timestamp(end_date).tz_localize("UTC"))
                #     ]
                # )  
        )

        #fill in task id with unique task id for NA task ID
        mask = patient_ledger_master["task_id"].isna()
        seq = range(1, mask.sum() + 1)
        # helper group key: real task_id stays, NaNs become "NO_TASK_1", "NO_TASK_2", ...
        patient_ledger_master["_grp"] = patient_ledger_master["task_id"].astype("object")
        patient_ledger_master.loc[mask, "_grp"] = [f"NO_TASK_{i}" for i in seq]

        grouped_patient_ledger = (
            patient_ledger_master
            .sort_values("id_credit_transaction", ascending=True)
            .groupby("_grp", as_index=False)
            # .groupby("task_id")
            .agg({
            "task_id": "first",
            "id_credit_transaction": "first",
            "related_invoice_id": "first",
            "Payment Date": "first",
            "Invoice Reference": "first",
            "patient_id": "first",
            "credit_owner": "first",
            "credit_owner_id": "first",
            "Patient Credit Owner Name" : "first",
            "Patient Name": "first",
            "Payment Method": "first",
            "Paid Credit Balance": "last",
            "Free Credit Balance": "last",
            "Paid Credit Usage": "sum",
            "Free Credit Usage": "sum",
            "invoice_patient_id": "first",
            "invoice_patient_name": "first",
            })
            .pipe(
                lambda d: d.assign(
                    invoice_patient_id=d["invoice_patient_id"].fillna(d["patient_id"])
                )
            )
            .pipe(
                lambda d: d.assign(
                    invoice_patient_name=d["invoice_patient_name"].fillna(d["Patient Name"])
                )
            )
            .drop(columns=
                [
                "_grp", 
                "patient_id"
                ])
            .rename(columns={
                "invoice_patient_id":"patient_id"
                })
            .reset_index()
        )
        return grouped_patient_ledger
    
    def get_alleviate_patient_ledger_master(
            self,
            start_date,
            end_date,
        ):

        history_start = date(2000, 1, 1)
        credit_payment_methods = ["CREDIT", "CREDIT_DEBIT", "TRANSFER", "DEBIT", "CASH"]
        patient_ledger_base  = self.get_alleviate_patient_ledger_base(history_start, end_date)
        core_taskrequirement_item = self.get_simplified_requirement_item()

        patient_ledger_master = (
            patient_ledger_base
            .merge(
                core_taskrequirement_item,
                left_on="task_id",
                right_on="task_id",
                how="left"
            )
            .assign(
                session_type=lambda df: df["item_name"]
                    .astype(str)
                    .apply(
                        lambda x: (
                            "Single Visit"
                            if "(Single Visit)" in x
                            else "Credit Tier"
                            if any(
                                k in x.lower()
                                for k in ["tier", "single credit", "free credit"]
                            )
                            else "Others"
                        )
                    )
            )
            .assign(
                **{
                    "Official Receipt Amount (RM)": lambda d: d.apply(
                        lambda row:
                            row["Session Amount (RM)"]
                            if (row["Session Amount (RM)"] > 0 and row["Payment Method"] in credit_payment_methods)
                            else 0,
                        axis=1,
                    )
                }
            )
            .assign(
            **{
                    "Free Credit (Complementary)": lambda d: d["Free Credit Usage"].where(d["Free Credit Usage"] > 0, 0),
                }
            )
            .assign(
                **{
                    "Free Credit Usage": lambda d: d["Free Credit Usage"].apply(
                        lambda x: x if x < 0 else 0  # negative → abs, positive→0
                    )
                }
            )
            # Adjust Paid Credit Usage: - If +ve and was moved → 0, If -ve → convert to +ve
            .assign(
                **{
                    "Paid Credit Usage": lambda d: d["Paid Credit Usage"].apply(
                        lambda x: x if x < 0 else 0
                    )
                }
            )
            # .assign(
            #     **{
            #         "Free Credit Usage": lambda d: d["Free Credit Usage"].where(
            #             d["Payment Method"].isna() | (d["Payment Method"] == ""),
            #             d["Free Credit Usage"].clip(upper=0)   # positive → 0, negative stays
            #         )
            #     }
            # )
            # .assign(
            #     **{
            #         "Paid Credit Usage": lambda d: d["Paid Credit Usage"].where(
            #             # 🟢 keep original when Payment Method is blank / NaN
            #             d["Payment Method"].isna() | (d["Payment Method"] == ""),
                        
            #             # 🔵 otherwise apply your rule
            #             d["Paid Credit Usage"].apply(lambda x: x if x < 0 else 0)
            #         )
            #     }
            # )
            .assign(
                **{
                    "Acknowledgement of Service Amount": lambda d: d["Paid Credit Usage"].abs()
                    + d["Free Credit Usage"].abs(),
                    "Single Visit Receipt (RM)": lambda df: df.apply(
                        lambda row: row["Official Receipt Amount (RM)"]
                        if row["session_type"] in ["Single Visit", "Others"]
                        else 0,
                        axis=1,
                    ),
                    "Credit Tier Receipt (RM)": lambda df: df.apply(
                        lambda row: row["Official Receipt Amount (RM)"]
                        if row["session_type"] == "Credit Tier"
                        else 0,
                        axis=1,
                    ),
                    "Invoice Type": lambda d: d.apply(
                        lambda row: (
                            "Official Receipt (OR)"
                            if row["Official Receipt Amount (RM)"] != 0
                            else "Acknowledgement of Service (AOS)"
                            if row["Acknowledgement of Service Amount"] != 0
                            else "Free Credit"
                        ),
                        axis=1,
                    ),
                }
            )

            .sort_values("id_credit_transaction", ascending=True)
            .assign(
                    paid_balance_before=lambda x:
                        x.groupby('Patient Credit Owner Name')['Paid Credit Balance'].shift(1).fillna(0),
                    free_balance_before=lambda x:
                        x.groupby('Patient Credit Owner Name')['Free Credit Balance'].shift(1).fillna(0),
                     # New columns: 2 steps before
                    paid_balance_before_x2=lambda x:
                        x.groupby('Patient Credit Owner Name')['Paid Credit Balance'].shift(2).fillna(0),
                    free_balance_before_x2=lambda x:
                        x.groupby('Patient Credit Owner Name')['Free Credit Balance'].shift(2).fillna(0),        
                    # **{'Paid Credit Balance':lambda x:
                    #     x['paid_balance_before'] + x['Paid Credit Usage']}
            )
            .loc[
                lambda x: x['Payment Date'].between(start_date, end_date)
            ]
            .reset_index(drop=True)
        )
        return patient_ledger_master
    
    # def _total_row_patient_ledger(self, df: pd.DataFrame) -> pd.DataFrame:
    #     """
    #     Add a TOTAL row:
    #     - Sum 'Debit (RM)' and 'Credit Usage'
    #     - Show the last non-null 'Running Credit Balance'
    #     - Put 'TOTAL' under 'Payment Method'
    #     - Never crash on empty / all-NaN columns
    #     """
    #     # Ensure required columns exist
    #     for col in ["Free Credit Balance", "Free Credit Usage", "Paid Credit Balance", "Paid Credit Usage"]:
    #         if col not in df.columns:
    #             df[col] = "" if col == "Payment Method" else pd.Series(dtype="float")

    #     # Coerce to numeric for reliable sums
    #     free_balance = pd.to_numeric(df["Free Credit Balance"], errors="coerce")
    #     free_use = pd.to_numeric(df["Free Credit Usage"], errors="coerce")
    #     paid_balance = pd.to_numeric(df["Paid Credit Balance"], errors="coerce")
    #     paid_use = pd.to_numeric(df["Paid Credit Usage"], errors="coerce")

    #     total_free = free_use.sum(min_count=1)
    #     total_paid = paid_use.sum(min_count=1)

    #     # Safe "last non-null"
    #     last_free_balance = free_balance.dropna().iloc[-1] if free_balance.dropna().size else ""
    #     last_paid_balance = paid_balance.dropna().iloc[-1] if paid_balance.dropna().size else ""

    #     total_row = pd.DataFrame([{
    #         **{col: "" for col in df.columns
    #         if col not in ["Free Credit Balance", "Free Credit Usage", "Paid Credit Balance", "Paid Credit Usage"]},
    #         "Payment Method": "TOTAL",
    #         "Free Credit Balance": last_free_balance,
    #         "Free Credit Usage": "" if pd.isna(total_free) else total_free,
    #         "Paid Credit Usage": "" if pd.isna(total_paid) else total_paid,
    #         "Paid Credit Balance": last_paid_balance,
    #     }])

    #     return pd.concat([df, total_row], ignore_index=True)
    
    # def get_patient_ledger(self, start_date, end_date, patient_id: Optional[int] = None):
    #     df = self.get_alleviate_patient_ledger(start_date, end_date, patient_id)
    #     return self._total_row_patient_ledger(df)
      
    def get_alleviate_patient_ledger_summary(self, end_date):
        """
        Build patient ledger summary for alleviate (credit owners).

        Notes:
            - Includes only payments made via SYSTEM_CREDIT.
            - Adds a TOTAL row at the bottom if there is at least one record.
        """
        start_date = date(1970, 1, 1)

        invoices = (
            self.get_alleviate_patient_ledger_master(start_date, end_date)[
                ["Payment Date", "Patient Name", "Paid Credit Balance", "Payment Method", "patient_id", "Patient Credit Owner Name"]
            ]
            .rename(
                columns={
                    "Paid Credit Balance": "Paid Credit Balance RM",
                }
            )
            .drop(
                columns=[
                    "patient_id",
                    "Patient Name",
                    "Payment Method",
                    "Payment Date",
                ]
            )
        )

        summary = (
            invoices
            .groupby("Patient Credit Owner Name")
            .agg({
                "Paid Credit Balance RM": "last",
            })
            .fillna(0)
            .reset_index()
        )

        # Drop rows where balance = 0
        summary = summary[summary["Paid Credit Balance RM"] != 0]

        if summary.empty:
            return summary

        total_value = summary["Paid Credit Balance RM"].sum()

        total_row = {col: "" for col in summary.columns}
        total_row["Patient Credit Owner Name"] = "TOTAL"
        total_row["Paid Credit Balance RM"] = total_value

        return pd.concat(
            [summary, pd.DataFrame([total_row])],
            ignore_index=True,
        )

    def get_patient_ledger_shared(
        self,
        start_date,
        end_date,
        patient_id=None,
    ):
        """
        Build the patient ledger (shared credits) dataframe and optionally export to Excel.
        """

        # 1. Load raw invoice data
        raw_df = self.get_alleviate_patient_ledger_master(start_date, end_date)

        # 2. Optional patient hierarchy filter (patient + owner + dependants)
        raw_df = self._filter_by_patient_hierarchy(raw_df, patient_id)

        # 3. Group into "shared" ledger view
        patient_shared = (
            raw_df
            .sort_values("id_credit_transaction", ascending=True)  # sort rows
            # .groupby("Invoice Reference")
            # .groupby("Invoice Reference", as_index=False,dropna=False)
            # .agg(
            #     {
            #         "Payment Date": "first",
            #         "Session Amount (RM)": "sum",
            #         "Payment Method": "first",
            #         "Paid Credit Balance": "first",
            #         "Free Credit Balance": "first",
            #         "Paid Credit Usage": "sum",
            #         "Free Credit Usage": "sum",
            #         "Patient Name": "first",
            #         "credit_owner": "first",
            #         "item_name": "first",
            #         "id_credit_transaction": "first",
            #     }
            # )
            # .reset_index()
            .rename(
                columns={
                    "Paid Credit Usage": "Paid Credit Deducted",
                    "Free Credit Usage": "Free Credit Deducted",
                    # "paid_balance_before": "Paid Credit Balance",
                    # "free_balance_before": "Free Credit Balance",
                    "Patient Credit Owner Name": "Credit Owner",
                    "invoice_patient_name": "Used By",
                    "Session Amount (RM)": "Invoice Amount",
                    "item_name": "Item",
                }
            )
        )

        # Ensure Credit Owner is always filled (if None, use Used By)
        patient_shared["Credit Owner"] = patient_shared["Credit Owner"].fillna(
            patient_shared["Used By"]
        )

        # Total remaining credits
        patient_shared["Total"] = (
            patient_shared["Paid Credit Balance"] + patient_shared["Free Credit Balance"]
        )

        # Final column order
        patient_shared = (
            patient_shared
                .reindex(
                    columns=[
                        "Payment Date",
                        "Item",
                        "Invoice Reference",
                        "Invoice Amount",
                        "Payment Method",
                        "Paid Credit Balance",
                        "Free Credit Balance",
                        "Total",
                        "Paid Credit Deducted",
                        "Free Credit Deducted",
                        "Used By",
                        "Credit Owner",
                        # "id_credit_transaction",
                    ]
                )
                .fillna("-")
        )
        return patient_shared
    
    def get_patient_ledger_individual(
        self,
        start_date,
        end_date,
        patient_id=None,
    ):
        """
        Return patient ledger report for a single patient (if patient_id is given),
        grouped by invoice.
        """
        
        df = (
            self.get_alleviate_patient_ledger_master(start_date, end_date)
            # Optional filter by patient_id
            # .pipe(
            #     lambda d: d[d["patient_id"] == patient_id]
            #     if patient_id is not None
            #     else d
            # )
            .pipe(self._filter_by_patient_hierarchy, patient_id)
            .pipe(lambda d: d if patient_id is None else d.loc[d["patient_id"] == patient_id])
            .sort_values("id_credit_transaction", ascending=True)
            # Group and aggregate
            .groupby("Invoice Reference", as_index=False, dropna=False)
            .agg(
                {
                    "Payment Date": "first",
                    "Session Amount (RM)": "sum",
                    "Payment Method": "first",
                    "Paid Credit Balance": "first",
                    "Free Credit Balance": "first",
                    "Paid Credit Usage": "sum",
                    "Free Credit Usage": "sum",
                    "Patient Credit Owner Name": "first",
                    "item_name": "first",
                    "invoice_patient_name": "first",
                }
            )
            # Rename columns
            .rename(
                columns={
                    "Paid Credit Usage": "Paid Credit Deducted",
                    "Free Credit Usage": "Free Credit Deducted",
                    "Patient Credit Owner Name": "Credit Owner",
                    "Session Amount (RM)": "Invoice Amount",
                    "item_name": "Item",
                    # "paid_balance_before": "Paid Credit Balance",
                    # "free_balance_before": "Free Credit Balance",
                    "invoice_patient_name": "Used By",
                }
            )
            # Add Total column
            .assign(
                Total=lambda d: d["Paid Credit Balance"] + d["Free Credit Balance"]
            )
            # Final column order
            .reindex(
                columns=[
                    "Payment Date",
                    "Item",
                    "Invoice Reference",
                    "Invoice Amount",
                    "Payment Method",
                    "Paid Credit Balance",
                    "Free Credit Balance",
                    "Total",
                    "Paid Credit Deducted",
                    "Free Credit Deducted",
                    "Used By",
                    "Credit Owner",
                ]
            )
            .fillna("-")
        )
        return df
    
    def get_credit_individual_history(self, start_date, end_date, patient_id=None):
        """
        If patient_id is provided, treat it as the credit owner ID.
        If this patient is NOT a real credit owner, raise an error.
        """
        history_start = date(2000, 1, 1)
        # Base dataframe with required data
        df = (
            self.get_alleviate_patient_ledger_master(history_start, end_date)
            # STEP 1 — Optional filter by patient hierarchy
            .pipe(self._filter_by_patient_hierarchy, patient_id)
            .pipe(lambda d: d if patient_id is None else d.loc[d["patient_id"] == patient_id])
            # STEP 2 — Exclude OR + specific session types
            .pipe(
                lambda d: d.loc[
                    ~(
                        (d["Invoice Type"] == "Official Receipt (OR)")
                        & d["session_type"].isin(["Others", "Single Visit"])
                    )
                ]
            )
            # STEP 3 — Credit-related computed columns
            .assign(
                **{
                    "Credits Issued": lambda d: np.where(
                        d["session_type"] == "Credit Tier",
                        (
                            d["Official Receipt Amount (RM)"]
                            + d["Free Credit (Complementary)"]
                        ).clip(lower=0),
                        0,
                    ),
                    "Credits Deducted": lambda d: (
                        d["Paid Credit Usage"] + d["Free Credit Usage"]
                    ).apply(lambda x: x if x < 0 else 0),
                    "Prior Credit Balance": lambda d: (
                        d["paid_balance_before"] + d["free_balance_before"]
                    ),
                    "Credit Balance": lambda d: (
                        d["Paid Credit Balance"] + d["Free Credit Balance"]
                    ),
                }
            )
            # STEP 4 — Rename + select columns
            .rename(
                columns={
                    "Payment Date": "Date",
                    "item_name": "Item",
                    "Invoice Reference": "Invoice Number",
                }
            )
            .pipe(lambda d: d.loc[(d["Date"] >= start_date) & (d["Date"] <= end_date)])
            .pipe(
                lambda d: d.loc[
                    :,
                    [
                        "Date",
                        "Item",
                        "Credits Issued",
                        "Prior Credit Balance",
                        "Credits Deducted",
                        "Credit Balance",
                        "Invoice Number",
                        "Patient Name",
                        "patient_id",
                    ],
                ]
            )
            .reset_index(drop=True)
        )
        return df
    
    def get_shared_credit_history(self, start_date, end_date, patient_id=None):
        history_start = date(2000, 1, 1)

        return (
            self.get_alleviate_patient_ledger_master(history_start, end_date)
            .pipe(self._filter_by_patient_hierarchy, patient_id)
            .pipe(
                lambda d: d[
                    ~(
                        (d["Invoice Type"] == "Official Receipt (OR)")
                        & d["session_type"].isin(["Others", "Single Visit"])
                    )
                ]
            )
            .assign(
                **{
                    "Credits Issued": lambda d: np.where(
                        d["session_type"] == "Credit Tier",
                        (d["Official Receipt Amount (RM)"] + d["Free Credit (Complementary)"]).clip(lower=0),
                        0,
                    ),
                    "Credits Deducted": lambda d: (
                        d["Paid Credit Usage"] + d["Free Credit Usage"]
                    ).apply(lambda x: x if x < 0 else 0),
                    "Prior Credit Balance": lambda d: (
                        d["paid_balance_before"] + d["free_balance_before"]
                    ),
                    "Credit Balance": lambda d: (
                        d["Paid Credit Balance"] + d["Free Credit Balance"]
                    ),
                }
            )
            .rename(
                columns={
                    "Payment Date": "Date",
                    "item_name": "Item",
                    "Invoice Reference": "Invoice Number",
                    "Patient Name": "Used By",
                }
            )
            .pipe(lambda d: d.loc[(d["Date"] >= start_date) & (d["Date"] <= end_date)])
            .loc[
                :,
                [
                    "Date",
                    "Item",
                    "Credits Issued",
                    "Prior Credit Balance",
                    "Credits Deducted",
                    "Credit Balance",
                    "Invoice Number",
                    "Used By",
                ],
            ]
            .reset_index(drop=True)
        )
    
    def get_transaction_history(self, start_date, end_date, patient_id= None):
        """
        Simple transaction history:
        Date | Item | Price | Payment Method | Invoice Number
        """
        grouped_invoice = self.get_all_invoices_grouped_master(start_date, end_date)
        single_taskrequirement_item = self.get_single_simplified_requirement_item()
        
        df = (
            grouped_invoice
            .merge(
                single_taskrequirement_item,
                left_on="task_id",
                right_on="task_id",
                how="left"
            )
            # .drop_duplicates(subset=["requirement_ID"])   # keep distinct requirement_id
            .reset_index(drop=True)
        )

        #Apply filter by patient_id
        if patient_id is not None:
            df = df[df['patient_id'] == patient_id]

        df = df.rename(columns={
            "item_name": "Item",
            "unit_price": "Price",
            "Invoice Reference": "Invoice Number",
        })[[
            "Payment Date",
            "Item",
            "Price",
            "Payment Method",
            "Invoice Number",
            "Patient Name",
            # "patient_id",
        ]]
        df = df[df["Payment Method"] != "SYSTEM_CREDIT"]

        return df
    
    def get_alleviate_appointment_master(
            self,
            start_date,
            end_date,
        ):
        """
        Get all appointments.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with appointments data
        """
        completed_task = self.db_table_manager.get_latest_task_status_df(
            start_date=start_date,
            end_date=end_date
        )
        core_task = self.db_table_manager.get_table("core_task")[["id","ref","remark","type_id"]]
        core_item = self.db_table_manager.get_table("core_item")
        core_tasktype = self.db_table_manager.get_table("core_tasktype")
        sales_itempricing = self.db_table_manager.get_table("sales_itempricing")
        clinic_appointmentdetail = self.db_table_manager.get_table("clinic_appointmentdetail")
        clinic_staff = self.db_table_manager.get_table("clinic_staff")

        patient_data = self.get_simplified_patient_data()

        alleviate_appointment= (
            core_task
            .merge(
                completed_task,
                left_on="id",
                right_on="task_id",
                how="inner"
            )
            .drop(
                columns=["id", "status"]
            )
            .rename(
            columns={
                "ref": "Appointment Reference",
                "remark": "Remark",
                "task_timestamp": "Timestamp",
            })
            .merge(
                core_tasktype,
                left_on="type_id",
                right_on="id",
                how="left"
            )
            .drop(
                columns=[
                    "id",
                    "category",
                    "type_id"
                ]
            )
            .loc[lambda df: df['name'] == 'Appointment']
            .rename(columns={"name":"Task Type"})
            .merge(
                clinic_appointmentdetail[
                [
                    "task_ptr_id", 
                    "status", 
                    "check_in_time", 
                    "check_out_time", 
                    "patient_id", 
                    "doctor_id", 
                    "session_item_id", 
                    "is_complementary"
                ]
            ],
                left_on="task_id",
                right_on="task_ptr_id",
                how="left"
            )
            .drop(
                columns=["task_ptr_id"]
            )
            .query("status == 'completed'")
            .rename(columns={"status":"Status"})
            .merge(
                clinic_staff[["id","role", "specialties", "first_name", "last_name"]],
                left_on="doctor_id",
                right_on="id",
                how="left"
            )
            .assign(full_name=lambda x: x['first_name'] + ' ' + x['last_name'])  # Combine first and last name
            .drop(columns=["first_name", "last_name", "doctor_id"])
            .rename(columns={"id":"doctor_id"})
            .merge(
                core_item[["id","name","sku"]],
                left_on="session_item_id",
                right_on="id",
                how="left"
            )
            .rename(columns=
                {
                "name":"Session Info",
                "full_name":"Therapist Name",
                "id": "Item_ID",
                "sku": "SKU",
            })
            .merge(
                sales_itempricing[["id","default_unit_price"]],
                left_on="Item_ID",
                right_on="id",
                how="left"
            )
            .drop(
                columns=[
                    "id",
                    "Item_ID",
                    "session_item_id"
                ]
            )
            .merge(
                self.get_simplified_patient_data()[["patient_id", "name"]],
                left_on="patient_id",
                right_on="patient_id",
                how="left"
            )
            .rename(columns=
                {
                "name":"Patient Name",
                "default_unit_price":"Session Amount (RM)",
                "role": "Role",
            })
            .assign(**{
                "Session Amount (RM)": lambda d: d["Session Amount (RM)"].where(
                    ~d["is_complementary"].fillna(False).astype(bool), 0
                ),
            "Charge Type": lambda d: d["is_complementary"]
            .fillna(False)
            .astype(bool)
            .map({True: "FOC", False: "Standard"})
            })
            .loc[lambda d: ~d["Status"].fillna("").str.casefold().str.contains("cancelled")]
        )

        appointment_columns = [
            "Timestamp",
            "Appointment Reference",
            # "Status",
            "Therapist Name",
            # "Role",
            "Patient Name",
            "Session Info",
            # "Task Type", 
            # "Remark",
            "doctor_id",
            "Charge Type",
            "Session Amount (RM)",      
        ]

        result_df = alleviate_appointment[appointment_columns]
        return result_df
    
    def _filter_and_total_appointment(self, df, filter_fn):
        """
        Add a total row.
        Keep NaN rows (for repeated Appointment Reference) but sum only unique ones.
        """
        total_amount = (
            df.dropna(subset=["Session Amount (RM)"])
            .drop_duplicates(subset=["Appointment Reference"])["Session Amount (RM)"]
            .sum()
        )

        total_row = pd.DataFrame([{
            **{col: "" for col in df.columns if col not in ["Session Amount (RM)", "Therapist Name"]},
            "Therapist Name": "TOTAL",
            "Session Amount (RM)": total_amount
        }])

        return pd.concat([df, total_row], ignore_index=True)
    
    def get_alleviate_appointment_all(self, start_date, end_date, doctor_id=None):
        df = self.get_alleviate_appointment_master(start_date, end_date)

        # Ensure doctor_id exists; if not, add it to get_alleviate_appointment_master's return
        # by including "doctor_id" in appointment_columns there.
        if doctor_id is not None:
            if "doctor_id" not in df.columns:
                raise KeyError("doctor_id not present in get_alleviate_appointment_master() output. "
                            "Add it to appointment_columns.")
            # normalise dtypes to avoid 6 vs "6" mismatches
            df = df.loc[df["doctor_id"].astype("Int64") == int(doctor_id)]

        # Run your totals helper
        result = self._filter_and_total_appointment(df, lambda d: True)

        # Now drop columns from the final output
        return result.drop(columns=["doctor_id", "patient_id"], errors="ignore")


    def get_all_invoices_therapist_condensed(
            self,
            start_date,
            end_date
        ):

        credit_payment_methods = ["CREDIT", "CREDIT_DEBIT", "TRANSFER", "DEBIT"]
        invoice_therapist = (
            self.get_all_invoices_master(start_date, end_date)[[
                "Posting Date",
                "Invoice Reference",
                "Patient Name",
                "Invoice Type",
                "Payment Date",
                "Payment Method",
                "Therapist",
                "Free Credit Usage",
                "Paid Credit Usage",
                # "Amount (RM)",
            ]]
            .assign(
            **{
                    "Amount (RM)": lambda d: d["Paid Credit Usage"].abs(),
                    "Free Credit (Complementary)": lambda d: d["Free Credit Usage"].where(d["Free Credit Usage"] > 0, 0),
                }
            )
            # 2) Zero-out positives in original usage
            .assign(
                **{
                    "Free Credit Usage": lambda d: d["Free Credit Usage"].apply(
                        lambda x: abs(x) if x < 0 else 0  # negative → abs, positive→0
                    )
                }
            )
            .assign(
                **{
                    "Credit Purchase": lambda d: d.apply(
                        lambda row:
                            row["Paid Credit Usage"]
                            if (row["Paid Credit Usage"] > 0 and row["Payment Method"] in credit_payment_methods)
                            else 0,
                        axis=1,
                    )
                }
            )
            # Adjust Paid Credit Usage:
            # - If +ve and was moved → 0, If -ve → convert to +ve
            .assign(
                **{
                    "Paid Credit Usage": lambda d: d["Paid Credit Usage"].apply(
                        lambda x: abs(x) if x < 0 else 0
                    )
                }
            )
            .drop_duplicates(subset="Invoice Reference")
            .sort_values("Posting Date", ascending=True)
        )

        # Reorder column so Complementary appears before Usage
        cols = list(invoice_therapist.columns)
        comp = cols.pop(cols.index("Free Credit (Complementary)"))
        usage_idx = cols.index("Free Credit Usage")
        cols.insert(usage_idx, comp)

        return invoice_therapist[cols]
    
    def get_all_invoices_condensed(self, start_date, end_date):
        df = self.get_all_invoices_therapist_condensed(start_date, end_date)
        return self._filter_and_total(df, lambda df: df["Amount (RM)"] >= 0)  # no filter

    def get_all_invoices_credit_condensed(self, start_date, end_date):
        df = self.get_all_invoices_therapist_condensed(start_date, end_date)
        return self._filter_and_total(df, lambda df: df["Payment Method"] == "SYSTEM_CREDIT")

    def get_all_invoices_noncredit_condensed(self, start_date, end_date):
        df = self.get_all_invoices_therapist_condensed(start_date, end_date)
        return self._filter_and_total(df, lambda df: df["Payment Method"] != "SYSTEM_CREDIT")
    

    def get_dashboard_invoice_master(self) -> pl.DataFrame:
        """
        Dashboard source: Invoices only
        Adds a 'Visit' type column (Single/Multiple) based on session name.
        """

        invoices = self.get_all_invoices_by_single_item(None, None)

        invoices = invoices.with_columns(
            pl.when(
                pl.col("Session Info")
                .cast(pl.Utf8)
                .str.contains(r"\(Single Visit\)")
            )
            .then(pl.lit("Single"))
            .otherwise(pl.lit("Multiple"))
            .alias("Visit")
        )

        columns_order = [
            "Payment Date",
            "Invoice Reference",
            "Patient Name",
            "Therapist",
            "SKU",
            "Payment Method",
            "Session Info",
            "Visit",
            "Official Receipt Amount (RM)",
            "Paid Credit Balance",
            "Free Credit Balance",
            "Acknowledgement of Service Amount",
            "Paid Credit Usage",
            "Free Credit Usage",
            "Collection in RM",
            "Amount by Item (RM)",
        ]

        return invoices.select(
            [c for c in columns_order if c in invoices.columns]
        )

       



    def get_dashboard_appointment_master(self):
        """
        Dashboard source: Appointments only
        """
        import datetime

        # Use a wide start date to include all appointments and end date as today
        start_date = datetime.date(2000, 1, 1)
        end_date = datetime.date.today()  # Today’s date

        # Call with safe defaults instead of None
        appointments = self.get_alleviate_appointment_master(start_date, end_date)

        appointment_cols = [
            "Appointment Reference", "Timestamp", "Therapist Name",
            "Patient Name", "Session Info", "Charge Type", "Session Amount (RM)"
        ]

        # Keep only available columns
        appointments_filtered = appointments[
            [c for c in appointment_cols if c in appointments.columns]
        ].copy()

        # Add a consistent data source label
        appointments_filtered["Data Source"] = "Appointment"

        return appointments_filtered
 


    def get_dashboard_patient_ledger_master(self):
        """
        Dashboard source: Patient Ledger only
        """
        ledger = self.get_alleviate_patient_ledger(None, None)
        ledger_cols = [
            "Invoice Reference", "Patient Name", "Invoice Type",
            "Invoice Amount (RM)", "Paid Credit Usage", "Free Credit Usage"
        ]
        ledger_filtered = ledger[[c for c in ledger_cols if c in ledger.columns]].copy()
        ledger_filtered["Data Source"] = "Patient Ledger"
        return ledger_filtered


    def get_dashboard_master(self):
        """
        Combine appointment and patient ledger for Superset.
        Invoice data kept separate to avoid duplicates.
        """
        appointments_df = self.get_dashboard_appointment_master()
        ledger_df = self.get_dashboard_patient_ledger_master()

        # Combine (stack) instead of merging to prevent duplication
        dashboard_master = pd.concat([appointments_df, ledger_df], ignore_index=True)

        return dashboard_master
    

    # --------------------------------------------------------- new ------------------------------------------
    def get_all_invoices_by_single_item(
        self,
        start_date,
        end_date,
    ) -> pl.DataFrame:
        """
        Combine invoice master + task requirement + compute item-level financials
        (Pure Polars, error-proof)
        """

        credit_payment_methods = ["CREDIT", "CREDIT_DEBIT", "TRANSFER", "DEBIT"]

        invoice_master = self.get_all_invoices_grouped_master(start_date, end_date)
        core_taskrequirement_item = self.get_single_simplified_requirement_item()

        df = (
            invoice_master
            .join(
                core_taskrequirement_item,
                on="task_id",
                how="left",
            )
        )

        invoice_item = (
            df
            .select([
                "id_credit_transaction",
                # "related_invoice_id",
                "Payment Date",
                "Invoice Reference",
                "Patient Name",
                "Therapist",
                "SKU",
                "Payment Method",
                # "Invoice Type",
                "item_name",
                # "Free Credit Before",
                # "Paid Credit Before",
                "Paid Credit Balance",
                "Free Credit Balance",
                "Paid Credit Usage",
                "Free Credit Usage",
                "Amount by Item (RM)",
            ])
            # .with_columns([
            #     pl.col("Paid Credit Before").alias("Paid_Credit_Balance"),
            #     pl.col("Free Credit Before").alias("Free_Credit_Balance"),
            # ])
            # Official Receipt Amount
            .with_columns(
                pl.when(
                    (pl.col("Amount by Item (RM)") > 0)
                    & pl.col("Payment Method").is_in(credit_payment_methods)
                )
                .then(pl.col("Amount by Item (RM)"))
                .otherwise(0)
                .alias("Official Receipt Amount (RM)")
            )
            # Collection + Free Credit Complementary
            .with_columns([
                pl.when(pl.col("Payment Method") == "SYSTEM_CREDIT")
                .then(pl.col("Paid Credit Usage"))
                .otherwise(pl.col("Official Receipt Amount (RM)"))
                .alias("Collection in RM"),

                pl.when(pl.col("Free Credit Usage") > 0)
                .then(pl.col("Free Credit Usage"))
                .otherwise(0)
                .alias("Free Credit (Complementary)"),
            ])
            # Normalize credit usage (only negatives kept)
            .with_columns([
                pl.when(pl.col("Free Credit Usage") < 0)
                .then(pl.col("Free Credit Usage"))
                .otherwise(0)
                .alias("Free Credit Usage"),

                pl.when(pl.col("Paid Credit Usage") < 0)
                .then(pl.col("Paid Credit Usage"))
                .otherwise(0)
                .alias("Paid Credit Usage"),
            ])
            # Acknowledgement of Service Amount
            .with_columns(
                (
                    pl.col("Paid Credit Usage").abs()
                    + pl.col("Free Credit Usage").abs()
                ).alias("Acknowledgement of Service Amount")
            )
            .rename({
                "item_name": "Session Info"
            })
            # zero-out duplicated SYSTEM_CREDIT invoice rows
            .with_columns(
                pl.when(
                    (pl.col("Payment Method") == "SYSTEM_CREDIT")
                    & pl.col("Invoice Reference")
                    .is_duplicated()
                )
                .then(0)
                .otherwise(pl.col("Paid Credit Balance"))
                .alias("Paid Credit Balance"),

                pl.when(
                    (pl.col("Payment Method") == "SYSTEM_CREDIT")
                    & pl.col("Invoice Reference")
                    .is_duplicated()
                )
                .then(0)
                .otherwise(pl.col("Free Credit Balance"))
                .alias("Free Credit Balance"),

                pl.when(
                    (pl.col("Payment Method") == "SYSTEM_CREDIT")
                    & pl.col("Invoice Reference")
                    .is_duplicated()
                )
                .then(0)
                .otherwise(pl.col("Acknowledgement of Service Amount"))
                .alias("Acknowledgement of Service Amount"),

                pl.when(
                    (pl.col("Payment Method") == "SYSTEM_CREDIT")
                    & pl.col("Invoice Reference")
                    .is_duplicated()
                )
                .then(0)
                .otherwise(pl.col("Paid Credit Usage"))
                .alias("Paid Credit Usage"),

                pl.when(
                    (pl.col("Payment Method") == "SYSTEM_CREDIT")
                    & pl.col("Invoice Reference")
                    .is_duplicated()
                )
                .then(0)
                .otherwise(pl.col("Free Credit Usage"))
                .alias("Free Credit Usage"),

                pl.when(
                    (pl.col("Payment Method") == "SYSTEM_CREDIT")
                    & pl.col("Invoice Reference")
                    .is_duplicated()
                )
                .then(0)
                .otherwise(pl.col("Collection in RM"))
                .alias("Collection in RM"),
            )
            .select([
                "Payment Date",
                "Invoice Reference",
                "Patient Name",
                "Therapist",
                "SKU",
                "Payment Method",
                # "Invoice Type",
                "Session Info",
                "Official Receipt Amount (RM)",
                "Paid Credit Balance",
                "Free Credit Balance",
                "Acknowledgement of Service Amount",
                "Paid Credit Usage",
                "Free Credit Usage",
                "Collection in RM",
                "Amount by Item (RM)",
            ])
        )

        return invoice_item

"""
Corroserv processor implementation.

Implements the ClientProcessor interface for Corroserv-specific processing.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

import polars as pl

from app.processor.base import ClientProcessor

@dataclass
class CorroservProcessor(ClientProcessor):
    """Processor for Corroserv (100% Polars)."""

    def is_applicable(self) -> bool:
        return (
            self.db_table_manager.site_name_str == "Corroserv"
            or self.db_table_manager.company_name_str == "Corroserv"
        )
    
    def get_corroserv_purchasing_module(self) -> pl.DataFrame:
        start_date = date(2025, 1, 1)
        end_date = date.today()

        purchase_order = (
            self.db_table_manager
            .get_detailed_purchase_order_master(start_date, end_date)
            .drop(
                ["Remark", "Description", "requirement_id"],
                strict=False,
            )
        )

        po_inv_link = (
            self.db_table_manager
            .get_table("purchasing_purchaseorderinvoicetasklink")
            .select(["purchase_order_task_id", "invoice_task_id"])
            .unique(subset=["invoice_task_id"])
        )

        invoice = (
            self.db_table_manager
            .get_detailed_purchase_invoice_master(start_date, end_date)
            .drop(["custom_data_y"], strict=False)
        )

        po_with_invoice = (
            po_inv_link
            .join(
                invoice,
                left_on="invoice_task_id",
                right_on="Task ID",
                how="left",
                suffix="_inv"
            )
            .drop(
                ["purchase_order_task_id_inv", "Postal Code", "PO Reference", "PO Task Ref"],
                strict=False,
            )
            # .rename({
            #     # "Reference": "Invoice Reference",
            # })
            .drop(["display_order", "custom_data_right"], strict=False)
        )

        po_combined = (
            purchase_order
            .join(
                po_with_invoice,
                left_on=["task_id", "SKU"],
                right_on=["purchase_order_task_id", "SKU"],
                how="left",
            )
            .drop(["purchase_order_task_id"], strict=False)
        )

        return po_combined


    def get_corroserv_warehouse_module(self) -> pl.DataFrame:
        start_date = date(2025, 1, 1)
        end_date = date.today()

        task_types = [
            "Outbound",
            "Inbound",
            "Receiving",
            "Repackage",
            "Adjust",
            "Transfer",
        ]

        frames = [
            self.db_table_manager.get_completed_task_transactions_by_task_type(
                task_type, start_date, end_date
            )
            for task_type in task_types
        ]

        warehouse = pl.concat(frames)

        task_status = self.db_table_manager.get_table("core_taskstatus")

        latest_status = (
            task_status
            .sort("timestamp", descending=True)
            .unique(subset=["task_id"], keep="first")
            .select(["task_id", "status"])
        )

        warehouse = (
            warehouse
            .join(latest_status, on="task_id", how="left", suffix="_latest")
            .with_columns(
                pl.coalesce(
                    pl.col("status_latest"),
                    pl.col("status")
                ).alias("status")
            )
            .drop(["status_latest"], strict=False)
            .drop(["Status"], strict=False)
        )

        return warehouse



    def get_corroserv_sales_module(self) -> pl.DataFrame:
        start_date = date(2025, 1, 1)
        end_date = date.today()

        sales_order = self.db_table_manager.get_detailed_sales_order_master(
            start_date, end_date
        )

        sales_invoice_link = self.db_table_manager.get_table(
            "sales_salesorderinvoicetasklink"
        )

        invoice_payment = (
            self.db_table_manager
            .get_table("sales_invoicepayment")
            .select(["task_id", "amount"])
        )

        sales = (
            sales_order
            .join(
                sales_invoice_link,
                left_on="task_id",
                right_on="sales_order_task_id",
                how="left",
            )
            .join(
                invoice_payment,
                left_on="invoice_task_id",
                right_on="task_id",
                how="left",
            )
            .with_columns([
                pl.col("amount").fill_null(0).alias("Paid"),
                (pl.col("Subtotal") - pl.col("amount").fill_null(0)).alias("Outstanding"),
            ])
            .drop(
                [
                    "sales_order_task_id",
                    "invoice_task_id",
                    "task_id_right",
                    "id",
                ],
                strict=False,
            )
        )

        return sales
    
    def get_corroserv_conversion(self, start_date: date, end_date: date) -> pl.DataFrame:
        c1 = (
            self.db_table_manager
            .get_table("core_task")
            .filter(pl.col("type_id").is_in([5, 6]))
        )

        task_status = self.db_table_manager.get_table("core_taskstatus")

        c1 = (
            c1.join(
                task_status.select(["task_id", "status"]),
                left_on="id",
                right_on="task_id",
                how="left",
            )
            .filter(pl.col("status") == "CTD")
            .drop("task_id")
        )

        task_details = pl.concat([
            self.db_table_manager
                .get_table("core_outboundtaskdetail")
                .with_columns(pl.lit("Outbound").alias("source")),
            self.db_table_manager
                .get_table("core_inboundtaskdetail")
                .with_columns(pl.lit("Inbound").alias("source")),
        ])

        c1 = c1.join(task_details, left_on="id", right_on="task_id", how="left")

        # (joins continue the same way — omitted for brevity)
        # ---
        # UNIT CONVERSION (CORE LOGIC)
        # ---

        c1 = c1.with_columns(
            pl.when(pl.col("item_type") == "Product")
            .then(
                pl.when(pl.col("uom") == "Liter")
                .then(pl.col("quantity_transaction") * pl.col("size"))
                .otherwise(
                    pl.col("quantity_transaction")
                    * pl.col("size")
                    * pl.col("value")
                )
            )
            .when(pl.col("item_type") == "Fiber")
            .then(pl.col("quantity_transaction") * pl.col("size"))
            .when(pl.col("item_type") == "Consumable")
            .then(pl.col("quantity_transaction") * pl.col("size"))
            .otherwise(0)
            .abs()
            .round(2)
            .alias("Exact Amount")
        )

        c1 = c1.with_columns(
            pl.when(pl.col("value").is_not_null() & (pl.col("value") != 1))
            .then(pl.lit("Liter"))
            .otherwise(pl.col("uom"))
            .alias("Unit After Conversion")
        )

        return c1
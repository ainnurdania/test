"""
Task-related database methods (Polars).
"""
from dataclasses import dataclass
from datetime import date
import polars as pl

from app.db.db_masters import DBMasters
from app.processor.client_processor_registry import processor_registry


@dataclass
class DBTasks(DBMasters):
    """Class for task-related database methods (Polars)."""

    # ==================================================
    # Latest task status
    # ==================================================
    def get_latest_task_status_df(self, start_date: date, end_date: date) -> pl.DataFrame:
        core_taskstatus = self.get_table("core_taskstatus")

        valid_statuses = ["CRT", "DRT", "PRG", "CTD", "STG"]

        return (
            core_taskstatus
            .with_columns(
                pl.col("timestamp").cast(pl.Datetime)
            )
            .filter(
                (pl.col("timestamp").dt.date() >= start_date) &
                (pl.col("timestamp").dt.date() <= end_date) &
                (pl.col("status").is_in(valid_statuses))
            )
            .with_columns(
                pl.col("timestamp")
                .max()
                .over("task_id")
                .alias("max_timestamp")
            )
            .filter(pl.col("timestamp") == pl.col("max_timestamp"))
            .with_columns(
                pl.col("timestamp").dt.date().alias("task_timestamp")
            )
            .drop(["id", "user_id", "timestamp", "max_timestamp"])
            .unique(subset=["task_id"])
        )

    # ==================================================
    # Completed tasks by type
    # ==================================================
    def get_completed_task_df_by_task_type(
        self, task_type: str, start_date: date, end_date: date
    ) -> pl.DataFrame:

        core_task = self.get_table("core_task")
        core_tasktype = self.get_table("core_tasktype")
        latest_status = self.get_latest_task_status_df(start_date, end_date)

        assert self.site_name_str, "site_name_str must be set"

        task_df = self._get_basic_task_df(
            latest_status, core_task, core_tasktype, task_type
        )

        processed = processor_registry.call_processor_method(
            "process_task_df",
            self,
            task_df,
            task_type
        )

        return processed if processed is not None else task_df

    # ==================================================
    def _get_basic_task_df(
        self,
        latest_task_status_df: pl.DataFrame,
        core_task: pl.DataFrame,
        core_tasktype: pl.DataFrame,
        task_type: str,
    ) -> pl.DataFrame:

        return (
            latest_task_status_df
            .join(core_task, left_on="task_id", right_on="id", how="left")
            .drop(["id", "created_date"], strict=False)
            .join(
                self.simplified_core_site,
                left_on="site_id",
                right_on="id",
                how="left"
            )
            .drop(["site_id"])
            .filter(pl.col("Site") == self.site_name_str)
            .join(core_tasktype, left_on="type_id", right_on="id", how="left")
            .drop(["type_id", "category"])
            .rename({
                "status": "Status",
                "task_timestamp": "Task Timestamp",
                "ref": "Task Reference",
                "remark": "Remark",
                "description": "Task Description",
                "name": "Task Type",
            })
            .filter(
                (pl.col("Task Type") == task_type) &
                (pl.col("Status") == "CTD")
            )
            .drop("Status")
            .fill_null("")
        )

    # ==================================================
    # Task df by posting date
    # ==================================================
    def get_task_df_by_posting_date(
        self, task_type: str, start_date: date, end_date: date
    ) -> pl.DataFrame:

        core_task = self.get_table("core_task")
        core_tasktype = self.get_table("core_tasktype")

        assert self.site_name_str, "site_name_str must be set"

        detail_table_map = {
            "Sales Quotation": "sales_quotationdetail",
            "Sales Order": "sales_salesorderdetail",
            "Sales Invoice": "sales_invoicedetail",
            "Purchase Order": "purchasing_purchaseorderdetail",
            "Purchase Invoice": "purchasing_invoicedetail",
            "Outbound": "core_outboundtaskdetail",
            "Receiving": "core_receivingtaskdetail",
            "Credit Note": "sales_creditnotedetail",
            "Debit Note": "sales_debitnotedetail",
        }

        if task_type not in detail_table_map:
            raise ValueError(f"Unsupported task type: {task_type}")

        details_df = self.get_table(detail_table_map[task_type])

        # Rename task_id / posting_date if needed
        rename_map = {}
        if task_type == "Credit Note" and "credit_note_task_id" in details_df.columns:
            rename_map["credit_note_task_id"] = "task_id"
        if task_type == "Debit Note" and "debit_note_task_id" in details_df.columns:
            rename_map["debit_note_task_id"] = "task_id"
        if "issuance_date" in details_df.columns:
            rename_map["issuance_date"] = "posting_date"

        if rename_map:
            details_df = details_df.rename(rename_map)

        # Normalize posting_date safely
        if details_df.schema.get("posting_date") == pl.Utf8:
            posting_date_expr = pl.col("posting_date").str.strptime(pl.Date, strict=False)
        else:
            posting_date_expr = pl.col("posting_date").cast(pl.Date)

        df = (
            core_task
            .join(details_df, left_on="id", right_on="task_id", how="inner")
            .with_columns(posting_date_expr.alias("posting_date"))
            .filter(
                (pl.col("posting_date") >= start_date) &
                (pl.col("posting_date") <= end_date)
            )
            .select([
                pl.col("id").alias("task_id"),
                "ref",
                "type_id",
                "site_id",
                "remark",
                "description",
                "posting_date",
            ])
            .join(
                self.simplified_core_site,
                left_on="site_id",
                right_on="id",
                how="left"
            )
            .drop(["site_id"])
            .filter(pl.col("Site") == self.site_name_str)
            .join(core_tasktype, left_on="type_id", right_on="id", how="left")
            .drop(["type_id"])
            .rename({
                "posting_date": "Posting Date",
                "ref": "task_ref",
                "remark": "task_remark",
                "description": "task_description",
                "name": "task_type",
                "category": "task_category",
            })
            .with_columns(
                pl.col("Posting Date").dt.strftime("%d-%m-%Y")
            )
            .fill_null("")
        )

        return df

    # ==================================================
    # Completed task transactions by task type
    # ==================================================
    def get_completed_task_transactions_by_task_type(
        self, task_type: str, start_date: date, end_date: date
    ) -> pl.DataFrame:

        core_taskrequirement = self.get_table("core_taskrequirement")
        core_item = self.get_table("core_item")
        core_itemtype = self.get_table("core_itemtype")
        core_uom = self.get_table("core_uom")
        core_tasktransaction = self.get_table("core_tasktransaction")
        core_location = self.get_table("core_location")

        df = (
            self.get_completed_task_df_by_task_type(task_type, start_date, end_date)
            .join(core_taskrequirement, on="task_id", how="left")
            .rename({"id": "requirement_id"})
            .join(core_item, left_on="item_id", right_on="id", how="left")
            .rename({"name": "Item Name", "sku": "SKU"})
            .join(core_uom, left_on="uom_id", right_on="id", how="left")
            .rename({"uom": "LHDN UOM", "uom_obm": "UOM"})
            .join(core_itemtype, left_on="type_id", right_on="id", how="left", suffix="_item")
            .rename({"name": "Item Type"})
            .join(
                    core_tasktransaction.drop(["status"], strict=False),
                    on="requirement_id",
                    how="left",
                )
            .rename({"quantity": "Quantity"})
            .join(
                core_location.select(["id", "name"]),
                left_on="location_id",
                right_on="id",
                how="left",
            )
            .rename({"name": "Location"}, strict=False)
            .drop(["id"], strict=False)
            .fill_null("")
        )

        processed = processor_registry.call_processor_method(
            "process_task_transactions",
            self,
            df,
            task_type,
            start_date,
            end_date
        )

        return processed if processed is not None else df

    # ==================================================
    # All completed task transactions
    # ==================================================
    def get_completed_task_transactions(self) -> pl.DataFrame:
        core_task = self.get_table("core_task")
        core_tasktype = self.get_table("core_tasktype")
        core_taskstatus = self.get_table("core_taskstatus")
        core_taskrequirement = self.get_table("core_taskrequirement")
        core_item = self.get_table("core_item")
        core_itemtype = self.get_table("core_itemtype")
        core_uom = self.get_table("core_uom")
        core_tasktransaction = self.get_table("core_tasktransaction")
        core_location = self.get_table("core_location")
        core_site = self.get_table("core_site")

        completed_tasks = (
            core_task
            .join(
                core_taskstatus.filter(pl.col("status") == "CTD"),
                left_on="id",
                right_on="task_id",
                how="inner"
            )
            .join(core_tasktype, left_on="type_id", right_on="id", how="left")
            .join(core_site, left_on="site_id", right_on="id", how="left")
            .filter(pl.col("name") == self.site_name_str)
            .rename({
                "id_x": "task_id",
                "ref": "task_ref",
                "timestamp": "task_timestamp",
                "name": "task_type",
            })
        )

        return (
            completed_tasks
            .join(core_taskrequirement, on="task_id", how="left")
            .join(core_item, left_on="item_id", right_on="id", how="left")
            .join(core_uom, left_on="uom_id", right_on="id", how="left")
            .join(core_itemtype, left_on="type_id", right_on="id", how="left")
            .join(
                    core_tasktransaction.drop(["status"], strict=False),
                    on="requirement_id",
                    how="left",
                )
            .join(core_location, left_on="location_id", right_on="id", how="left")
            .rename({
                "quantity": "transaction_quantity",
                "name": "location_name",
                "sku": "item_sku",
            })
            .fill_null("")
        )

"""
Task-related database methods.
"""

from dataclasses import dataclass
from datetime import date
import pandas as pd

from app.db.db_masters import DBMasters
from app.processors.client_processor_registry import processor_registry


@dataclass
class DBTasks(DBMasters):
    """Class for task-related database methods."""

    def get_latest_task_status_df(self, start_date, end_date):
        """
        Get the latest task status dataframe.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with latest task statuses
        """
        core_taskstatus = self.get_table("core_taskstatus")
        core_taskstatus["timestamp"] = pd.to_datetime(core_taskstatus["timestamp"], errors="coerce")
        valid_statuses = ["CRT", "DRT", "PRG", "CTD", "STG"]

        latest_task_status_df = (
            core_taskstatus.loc[
                (core_taskstatus["timestamp"].dt.date >= start_date)
                & (core_taskstatus["timestamp"].dt.date <= end_date)
                & (core_taskstatus["status"].isin(valid_statuses)),
                "task_id",
            ]
            .drop_duplicates()
            .sort_values(ascending=True)
            .to_frame(name="task_id")  # convert to df
            .merge(core_taskstatus, on="task_id", how="left")
            .assign(
                max_timestamp=lambda df: df.groupby("task_id")[
                    "timestamp"
                ].transform("max")
            )  # take latest timestamp
            .query("timestamp == max_timestamp")
            .drop(columns="max_timestamp")
            .assign(task_timestamp=lambda df: df["timestamp"].dt.date)
            .drop(columns=["id", "user_id", "timestamp"])
            .reset_index(drop=True)
        )

        return latest_task_status_df

    def get_completed_task_df_by_task_type(
        self, task_type, start_date, end_date
    ):
        """
        Get completed tasks of a specific type within a date range.

        Args:
            task_type: The type of task to filter for
            start_date: The start date for filtering tasks
            end_date: The end date for filtering tasks

        Returns:
            DataFrame containing the filtered tasks
        """
        core_task = self.get_table("core_task")
        core_tasktype = self.get_table("core_tasktype")
        latest_task_status_df = self.get_latest_task_status_df(
            start_date, end_date
        )

        assert self.site_name_str, "site_name_str must be set"

        # Get basic task information
        task_df_by_task_type = self._get_basic_task_df(
            latest_task_status_df, core_task, core_tasktype, task_type
        )

        # Process the task dataframe using the appropriate client processor
        processed_df = processor_registry.call_processor_method(
            'process_task_df',
            self,
            task_df_by_task_type, 
            task_type
        )
        
        # If no processor is found or it doesn't have the method,
        # use the original dataframe
        if processed_df is None:
            return task_df_by_task_type
            
        return processed_df

    def _get_basic_task_df(
        self, latest_task_status_df, core_task, core_tasktype, task_type
    ):
        """
        Get the basic task dataframe with common processing applied.

        Args:
            latest_task_status_df: DataFrame with latest task statuses
            core_task: DataFrame with core task data
            core_tasktype: DataFrame with task type data
            task_type: The type of task to filter for

        Returns:
            Processed DataFrame with basic task information
        """
        return (
            latest_task_status_df.merge(
                core_task, left_on="task_id", right_on="id"
            )
            .drop(columns=["id", "created_date"])
            .merge(
                self.simplified_core_site,
                left_on="site_id",
                right_on="id",
            )
            .drop(columns=["site_id", "id"])
            .loc[lambda x: x["Site"] == self.site_name_str]
            .merge(core_tasktype, left_on="type_id", right_on="id")
            .drop(columns=["type_id", "id", "category"])
            .rename(
                columns={
                    "status": "Status",
                    "task_timestamp": "Task Timestamp",
                    "ref": "Task Reference",
                    "remark": "Remark",
                    "description": "Task Description",
                    "name": "Task Type",
                }
            )
            .replace(
                {
                    "task_remark": {None: ""},
                    "task_description": {None: ""},
                },
            )
            .loc[lambda x: x["Task Type"] == task_type]
            # .loc[lambda x: x["Task Type"].isin(task_type)]
            .loc[lambda x: x["Status"] == "CTD"]
            .drop(columns=["Status"])
            .fillna("")
        )

    def get_task_df_by_posting_date(
        self, task_type, start_date: date, end_date: date
    ):
        """
        Get task dataframe by posting date.

        Args:
            task_type: Type of task to filter for
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with tasks filtered by posting date
        """
        start_date = pd.to_datetime(start_date)
        end_date = pd.to_datetime(end_date)
        core_task = self.get_table("core_task")
        core_tasktype = self.get_table("core_tasktype")

        assert self.site_name_str, "site_name_str must be set"

        if task_type == "Sales Quotation":
            details_df = self.get_table("sales_quotationdetail")
        elif task_type == "Sales Order":
            details_df = self.get_table("sales_salesorderdetail")
        elif task_type == "Sales Invoice":
            details_df = self.get_table("sales_invoicedetail")
        elif task_type == "Purchase Order":
            details_df = self.get_table("purchasing_purchaseorderdetail")
        elif task_type == "Purchase Invoice":
            details_df = self.get_table("purchasing_invoicedetail")
        elif task_type == "Outbound":
            details_df = self.get_table("core_outboundtaskdetail")
        elif task_type == "Receiving":
            details_df = self.get_table("core_receivingtaskdetail")
        elif task_type == "Credit Note":
            details_df = self.get_table("sales_creditnotedetail")
        

            # Rename columns only for Credit Note
            rename_map = {}
            if "credit_note_task_id" in details_df.columns:
                rename_map["credit_note_task_id"] = "task_id"
            if "issuance_date" in details_df.columns:
                rename_map["issuance_date"] = "posting_date"

            if rename_map:
                details_df = details_df.rename(columns=rename_map)
        elif task_type == "Debit Note":
            details_df = self.get_table("sales_debitnotedetail")

            # Rename columns only for Debit Note
            rename_map = {}
            if "debit_note_task_id" in details_df.columns:
                rename_map["debit_note_task_id"] = "task_id"
            if "issuance_date" in details_df.columns:
                rename_map["issuance_date"] = "posting_date"

            if rename_map:
                details_df = details_df.rename(columns=rename_map)
        else:
                raise ValueError(f"Unsupported task type: {task_type}")

        initial_columns_to_filter = [
            "id_x",
            "ref",
            "type_id",
            "site_id",
            "remark",
            "description",
            "posting_date",
        ]
        if task_type == "Outbound":
            initial_columns_to_filter += [
                "driver_details",
                "la_number",
                "vehicle_number",
            ]

        task_df = (
            core_task.merge(
                details_df,
                left_on="id",
                right_on="task_id",
            )
            .assign(posting_date=lambda df: pd.to_datetime(df["posting_date"], errors="coerce"))
            [initial_columns_to_filter]
        )

        # Apply posting date filters with handles None values
        if start_date is not None:
            task_df = task_df.loc[task_df["posting_date"] >= start_date]

        if end_date is not None:
            task_df = task_df.loc[task_df["posting_date"] <= end_date]

        # Continue pipeline
        task_df = (
            task_df
            .rename(columns={"id_x": "task_id"})
            .merge(self.simplified_core_site, left_on="site_id", right_on="id")
            .drop(columns=["site_id", "id"])
            .loc[lambda x: x["Site"] == self.site_name_str]
            .merge(core_tasktype, left_on="type_id", right_on="id")
            .drop(columns=["type_id", "id"])
            .rename(
                columns={
                    "posting_date": "Posting Date",
                    "ref": "task_ref",
                    "remark": "task_remark",
                    "description": "task_description",
                    "name": "task_type",
                    "category": "task_category",
                }
            )
            .replace({
                "task_remark": {None: ""},
                "task_description": {None: ""},
            })
        )

        # This line to remove T00:00:00 from the Posting Date
        task_df["Posting Date"] = task_df["Posting Date"].dt.strftime("%d-%m-%Y")

        return task_df

    def get_completed_task_transactions_by_task_type(
        self, task_type, start_date, end_date
    ):
        """
        Get completed task transactions by task type.

        Args:
            task_type: Type of task to filter for
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with completed task transactions
        """
        core_taskrequirement = self.get_table("core_taskrequirement")
        core_item = self.get_table("core_item")
        core_itemtype = self.get_table("core_itemtype")
        core_uom = self.get_table("core_uom")
        core_tasktransaction = self.get_table("core_tasktransaction")
        core_location = self.get_table("core_location")

        completed_task_transactions_by_task_type = (
            self.get_completed_task_df_by_task_type(
                task_type, start_date, end_date
            )
            .merge(
                core_taskrequirement,
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .drop(
                columns=["custom_data"]
            )
            .rename(
                columns={
                    "id": "requirement_id",
                }
            )
            .drop(
                columns=[
                    "quantity",
                    "location_id",
                    "status",
                ]
            )
            .merge(
                core_item,
                how="left",
                left_on="item_id",
                right_on="id",
            )
            .drop(
                columns=[
                    "id",
                    "item_id",
                    "uuid",
                    "company_id",
                    "size",
                    "parent_item_id",
                    "uom2",
                    "classification_code",
                    "tax_type",
                    "status",
                    "timestamp",
                    "custom_data"
                ]
            )
            .rename(
                columns={
                    "name": "Item Name",
                    "sku": "SKU",
                }
            )
            .merge(
                core_uom,
                how="left",
                left_on="uom_id",
                right_on="id",
            )
            .drop(
                columns=[
                    "uom_id",
                    "id",
                    "type",
                    "timestamp",
                ]
            )
            .rename(
                columns={
                    "uom": "LHDN UOM",
                    "uom_obm": "UOM",
                }
            )
            .merge(
                core_itemtype,
                how="left",
                left_on="type_id",
                right_on="id",
            )
            .drop(
                columns=[
                    "id",
                    "type_id",
                    "asset",
                    "type",
                ]
            )
            .rename(
                columns={
                    "name": "Item Type",
                }
            )
            .merge(
                core_tasktransaction,
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .drop(
                columns=[
                    "requirement_id",
                    "id",
                    "remark",
                    "type",
                ]
            )
            .rename(
                columns={
                    "quantity": "Quantity",
                    "status": "Status",
                }
            )
            .merge(
                core_location,
                how="left",
                left_on="location_id",
                right_on="id",
            )
            .drop(
                columns=[
                    "location_id",
                    "id",
                    "uuid",
                    "site_id",
                    "type",
                    "timestamp",
                ]
            )
            .rename(
                columns={
                    "name": "Location",
                },
            )
        )

        # Process task transactions using the appropriate client processor
        processed_df = processor_registry.call_processor_method(
            'process_task_transactions',
            self,
            completed_task_transactions_by_task_type,
            task_type,
            start_date,
            end_date
        )
        
        # If no processor is found or it doesn't have the method,
        # use the original dataframe
        if processed_df is None:
            return completed_task_transactions_by_task_type
            
        return processed_df

    # TODO: IS this even being used apart from Invntory Hygiene???
    def get_completed_task_transactions(self):
        """Get all completed task transactions."""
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

        completed_task_statuses = core_taskstatus[
            core_taskstatus["status"] == "CTD"
        ]
        completed_tasks = (
            core_task.merge(
                completed_task_statuses,
                left_on="id",
                right_on="task_id",
            )
            .drop(
                columns=[
                    "task_id",
                    "status",
                    "created_date",
                    "user_id",
                    "id_y",
                ]
            )
            .merge(core_tasktype, left_on="type_id", right_on="id")
            .drop(
                columns=[
                    "type_id",
                    "id",
                    "remark",
                    "description",
                    "category",
                ]
            )
            .rename(
                columns={
                    "id_x": "task_id",
                    "ref": "task_ref",
                    "timestamp": "task_timestamp",
                    "name": "task_type",
                }
            )
            .merge(core_site, left_on="site_id", right_on="id")
            .drop(
                columns=[
                    "site_id",
                    "id",
                    "uuid",
                    "company_id",
                    "timestamp",
                ]
            )
            .rename(
                columns={
                    "name": "site",
                }
            )
            .loc[lambda x: x["site"] == self.site_name_str]
        )

        completed_task_requirements = (
            completed_tasks.merge(
                core_taskrequirement, left_on="task_id", right_on="task_id"
            )
            .rename(
                columns={
                    "id": "requirement_id",
                }
            )
            .drop(
                columns=[
                    "quantity",
                    "location_id",
                    "status",
                ]
            )
            .merge(core_item, left_on="item_id", right_on="id")
            .drop(
                columns=[
                    "id",
                    "item_id",
                    "uuid",
                    "company_id",
                    "size",
                    "parent_item_id",
                    "uom2",
                    "classification_code",
                    "tax_type",
                    "status",
                    "timestamp",
                ]
            )
            .rename(
                columns={
                    "name": "item_name",
                    "sku": "item_sku",
                }
            )
            .merge(core_uom, left_on="uom_id", right_on="id", how="left")
            .drop(
                columns=[
                    "uom_id",
                    "id",
                    "type",
                    "timestamp",
                ]
            )
            .merge(core_itemtype, left_on="type_id", right_on="id")
            .drop(
                columns=[
                    "id",
                    "type_id",
                    "asset",
                ]
            )
            .rename(
                columns={
                    "name": "item_type",
                    "type": "item_category",
                }
            )
        )

        completed_task_transactions = (
            completed_task_requirements.merge(
                core_tasktransaction,
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .drop(
                columns=[
                    "requirement_id",
                    "id",
                    "remark",
                    "type",
                ]
            )
            .rename(
                columns={
                    "quantity": "transaction_quantity",
                    "status": "transaction_status",
                }
            )
            .merge(core_location, left_on="location_id", right_on="id")
            .drop(
                columns=[
                    "location_id",
                    "id",
                    "uuid",
                    "site_id",
                    "type",
                    "timestamp",
                ]
            )
            .rename(
                columns={
                    "site_id_x": "site_id",
                    "name": "location_name",
                },
            )
        )

        return completed_task_transactions


    def rextest(self):
        """
        OMS TEST
        """
        core_task = self.get_table("core_task")
        core_taskstatus = self.get_table("core_taskstatus")
        core_taskrequirement = self.get_table("core_taskrequirement")
        core_taskrequirementdetail = self.get_table("core_taskrequirementdetail")
        core_tasktransaction = self.get_table("core_tasktransaction")
        core_tasktransactiondetail = self.get_table("core_tasktransactiondetail")
        core_inventoryreservedquantity = self.get_table("core_inventoryreservedquantity")
        logistics_deliverytasktransactiondetail = self.get_table("logistics_deliverytasktransactiondetail")
        logistics_deliverytasktransactiondetail_images = self.get_table("logistics_deliverytasktransactiondetail_images")
        core_itemreservedquantity = self.get_table("core_itemreservedquantity")
        core_inventorywriteoff = self.get_table("core_inventorywriteoff")
        core_outboundtaskdetail = self.get_table("core_outboundtaskdetail")
        rex = ( 
            core_task[["id", "site_id"]]
                .rename(columns={
                "id": "task_id",
            })
            .loc[lambda df: df["site_id"] == 6]
            .merge(
                core_taskstatus[["id", "task_id"]]
                    .rename(columns={
                        "id": "taskstatusid",
                    }),
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .merge(
                core_outboundtaskdetail[["id", "task_id"]]
                    .rename(columns={
                        "id": "outboundid",
                    }),
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .merge(
                core_taskrequirement[["id", "task_id"]]
                    .rename(columns={
                        "id": "requirement_id",
                    }),
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .merge(
                core_taskrequirementdetail[["id", "requirement_id"]]
                    .rename(columns={
                        "id": "trd_id",
                    }),
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .merge(
                core_tasktransaction[["id", "requirement_id"]]
                    .rename(columns={
                        "id": "transaction_id",
                    }),
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .merge(
                core_tasktransactiondetail[["id", "transaction_id"]]
                    .rename(columns={
                        "id": "transactiondetail_id",
                    }),
                how="left",
                left_on="transaction_id",
                right_on="transaction_id",
            )
            .merge(
                core_inventoryreservedquantity[["id", "transaction_id"]]
                    .rename(columns={
                        "id": "itemreserve_id",
                    }),
                how="left",
                left_on="transaction_id",
                right_on="transaction_id",
            )
            .merge(
                logistics_deliverytasktransactiondetail[["id", "transaction_id"]]
                    .rename(columns={
                        "id": "deliverytasktransactiondetail_id",
                    }),
                how="left",
                left_on="transaction_id",
                right_on="transaction_id",
            )
            .merge(
                logistics_deliverytasktransactiondetail_images[["id", "deliverytasktransactiondetail_id"]]
                    .rename(columns={
                        "id": "image_id",
                    }),
                how="left",
                left_on="deliverytasktransactiondetail_id",
                right_on="deliverytasktransactiondetail_id",
            )
            .merge(
                core_itemreservedquantity[["id", "requirement_id"]]
                    .rename(columns={
                        "id": "item_reserveid",
                    }),
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
        )
        return rex
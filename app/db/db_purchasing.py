"""
Purchasing-related database methods.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.db.db_sales import DBSales
from app.processors.client_processor_registry import processor_registry
import pandas as pd
import numpy as np

@dataclass
class DBPurchasing(DBSales):
    """Class for purchasing-related database methods."""

    def get_detailed_purchase_order_master(
        self,
        start_date: date,
        end_date: date
    ):
        """
        Get detailed purchase order master data.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with detailed purchase order data
        """
        purchasing_purchaseorderdetail = self.get_table(
            "purchasing_purchaseorderdetail"
        )
        task_df = self.get_task_df_by_posting_date(
            "Purchase Order", start_date, end_date
        )
        core_taskrequirement = self.get_table("core_taskrequirement")
        get_latest_task_status_df = self.get_latest_task_status_df(start_date, end_date)
        purchasing_purchaseorderrequirement = self.get_table("purchasing_purchaseorderrequirement")
        # purchasing_purchaseorderreceivingtasklink = self.get_table("purchasing_purchaseorderreceivingtasklink")[["purchase_order_task_id", "receiving_task_id"]]

        purchase_order_task_df = (
            task_df.loc[lambda x: x["task_type"] == "Purchase Order"]
            .loc[lambda x: x["Site"] == self.site_name_str]
            .merge(
                purchasing_purchaseorderdetail,
                left_on="task_id",
                right_on="task_id",
            )
            .drop(
                columns=[
                    "id",
                    "task_type",
                    "task_category",
                ]
            )
            .rename(
                columns={
                    # "status": "Task Status",
                    "task_timestamp": "Datetime",
                    "task_ref": "Reference",
                    "task_remark": "Remark",
                    "task_description": "Description",
                    "task_type": "Description",
                    "posting_date": "Posting Date",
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
                self.simplified_purchasing_supplier,
                how="left",
                left_on="supplier_id",
                right_on="id",
            )
            .drop(columns=["supplier_id", "id"])
            # Purchase Order specific columns
            .drop(
                columns=[
                    "quotation_task_id",
                ]
            )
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
        )
        # Clean column names and drop duplicates to prevent dtype errors
        purchase_order_task_df.columns = [col.strip() for col in purchase_order_task_df.columns]
        purchase_order_task_df = purchase_order_task_df.loc[:, ~purchase_order_task_df.columns.duplicated()]

        # Replace .query() with .loc[] for safety
        purchase_order_task_df = purchase_order_task_df.loc[purchase_order_task_df["status"] != "CNC"]

        purchase_order_task_df = (
            purchase_order_task_df
            # .query('status != "CNC"')  # filter out CNC rows
            .drop(columns=["location_id"])
            .rename(
                columns={
                    "id": "requirement_id",
                    "status": "Requirement Status",
                    "quantity": "Quantity Ordered",
                }
            )
            .merge(
                self.simplified_core_item,
                how="left",
                left_on="item_id",
                right_on="id",
            )
            .drop(columns=["item_id", "id", "Company"])
            .merge(
                purchasing_purchaseorderrequirement,
                how="left",
                left_on="requirement_id",
                right_on="requirement_id",
            )
            .drop(
                columns=[
                    "id",
                    # "requirement_id",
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
                    line["unit_price"] * (1 + line["Tax Rate"] / 100), 2
                )
            )
            .assign(
                subtotal=lambda line: line["Quantity Ordered"] * line["unit_price"]
            )
            .assign(
                net_total=lambda line: (
                    line["Quantity Ordered"] * line["net_unit_price"]
                )
            )
            .rename(
                columns={
                    "unit_price": "Gross Price (Unit)",
                    "net_unit_price": "Net Price (Unit)",
                    "remark": "Requirement Description",
                    "subtotal": "Subtotal",
                    "net_total": "Net Total",
                }
            )
            .merge(
                get_latest_task_status_df[["status","task_id"]],
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .rename(columns={"status":"Status"})
            .fillna("")
        )

        return purchase_order_task_df

    def get_condensed_purchase_order_master(
        self, 
        start_date: date, 
        end_date: date
    ):
        """
        Get condensed purchase order master data.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with condensed purchase order data
        """
        detailed_purchase_order_master = (
            self.get_detailed_purchase_order_master(
                start_date,
                end_date,
            )
        )

        sum_df = detailed_purchase_order_master.groupby(
            "Reference",
            as_index=False,
        ).agg(
            {
                "Subtotal": "sum",
                "Net Total": "sum",
            }
        )

        condensed_purchase_order_master = (
            detailed_purchase_order_master.drop(
                columns=["Subtotal", "Net Total"]
            )
            .drop_duplicates(subset=["Reference"])
            .merge(sum_df, on="Reference")
            .rename(
                columns={
                    "expected_date": "Expected Date",
                    "discount": "Discount",
                    "litre_multiplier": "Litre Multiplier",
                }
            )
            .loc[
                :,
                [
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
                ],
            ]
        )

        return condensed_purchase_order_master

    def get_detailed_purchase_invoice_master(
        self, start_date: date, end_date: date
        ):
        """
        Get detailed Purchase invoice master data.
        
        Args:
            start_date: Start date for filtering
            end_date: End date for filtering
            
        Returns:
            DataFrame with detailed Purchase invoice data
        """

        core_taskrequirementlink = self.get_table(
            "core_taskrequirementlink"
        )
        get_latest_task_status_df = self.get_latest_task_status_df(start_date, end_date)
        purchasing_invoicedetail = self.get_table("purchasing_invoicedetail")
        task_df = self.get_task_df_by_posting_date(
            "Purchase Invoice", start_date, end_date
        )
        core_taskstatus = self.get_table("core_taskstatus")
        core_taskrequirement = self.get_table("core_taskrequirement")
        purchasing_invoicerequirement = self.get_table("purchasing_invoicerequirement")

        purchase_invoice_task_df = (
            task_df.loc[lambda x: x["task_category"] == "PUR"]
            .loc[lambda x: x["task_type"] == "Invoice"]
            .loc[lambda x: x["Site"] == self.site_name_str]
            .merge(
                core_taskrequirement,
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
            .query('status != "CNC"')  # filter out CNC rows
            .drop(
                columns=[
                    "quantity",
                    "location_id",
                    "status",
                    "item_id"
                ]
            )
            .rename(
                columns={
                    "id": "invoice_requirement_id",
                }
            )
            .merge(
                core_taskrequirementlink,
                how="left",
                left_on="invoice_requirement_id",
                right_on="child_requirement_id",
            )
            .drop(
                columns=["id"]
            )
            .rename(
                columns={
                    "child_requirement_id": "invoice_requirement_id",
                    "parent_requirement_id": "grn_requirement_id",
                }
            )
            .merge(
                core_taskrequirementlink,
                how="left",
                left_on="grn_requirement_id",
                right_on="child_requirement_id",
            )
            .drop(
                columns=[
                    "id",
                    "grn_requirement_id",
                    "invoice_requirement_id",
                    "child_requirement_id"
                    ]
            )
            .rename(
                columns={
                    "parent_requirement_id": "po_requirement_id",
                }
            )
            .merge(
                core_taskrequirement,
                how="left",
                left_on="po_requirement_id",
                right_on="id",
            )
            .drop(
                columns=[
                    "id",
                    "quantity",
                    "location_id",
                    "status",
                    "item_id",
                    "task_type",
                    "task_category",
                    "po_requirement_id"
                ]
            )
            .rename(
                columns={
                    "task_id_x": "task_id",
                    "task_id_y": "purchase_order_task_id",
                }
            )
            .drop_duplicates(subset=["task_id"])
            .merge(
                self.simplified_po_task_df,
                how="left",
                left_on="purchase_order_task_id",
                right_on="task_id",
            )
            .drop(
                columns=[
                    "purchase_order_task_id",
                    "task_id_y",
                ]
            )
            .rename(
                columns={
                    "task_id_x": "task_id",
                    "task_ref_x": "Reference",
                    "task_ref_y": "PO Reference",
                }
            )
            .merge(
                purchasing_invoicedetail,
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
                ]
            )
            .assign(due_date=lambda x: x["due_date"].fillna(x["posting_date"]))
            .rename(
                columns={
                    "task_remark": "Remark",
                    "task_description": "Description",
                    "posting_date": "Posting Date",
                    "address_city": "City",
                    "address_country": "Country",
                    "address_line0": "Address Line 1",
                    "address_line1": "Address Line 2",
                    "address_line2": "Address Line 3",
                    "address_postal_code": "Postal Code",
                    "address_state": "State",
                    "contact_person": "Contact Person",
                    "due_date": "Due Date",
                    "payment_term": "Payment Term Days",
                }
            )
            .merge(
                self.get_table("core_task"),
                how="left",
                left_on="purchase_order_task_id",
                right_on="id",
            )
            .drop(
                columns=[
                    "purchase_order_task_id",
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
                    "ref": "PO Task Ref",
                }
            )
            .merge(
                core_taskrequirement,
                how="left",
                left_on="task_id",
                right_on="task_id",
            )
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
                purchasing_invoicerequirement,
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
                subtotal=lambda line: (
                    line["Quantity"] * line["Gross Price (Unit)"]
                )
            )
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
                total_tax=lambda line: line["unit_tax"] * line["Quantity"],
            )
            .rename(
                columns={
                    "unit_tax": "Tax (Unit)",
                    "total_tax": "Tax (Total)",
                }
            )
            .assign(
                net_unit_price=lambda line: round(
                    line["Gross Price (Unit)"]
                    + line["Tax (Unit)"],
                    2,
                )
            )
            .rename(
                columns={
                    "net_unit_price": "Net Price (Unit)",
                }
            )
            .assign(
                net_total=lambda line: (
                    line["Quantity"] * line["Net Price (Unit)"]
                )
            )
            .rename(
                columns={
                    "net_total": "Net Total",
                    "task_id": "Task ID",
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
            .merge(
                get_latest_task_status_df[["status","task_id"]],
                how="left",
                left_on="Task ID",
                right_on="task_id",
            )
            .rename(columns={"status":"Status"})
            .fillna("")
        )
        
        return purchase_invoice_task_df

    def get_condensed_purchase_invoice_master(
        self, start_date: date, end_date: date
        ):
        """
            Get condensed purchase invoice master data.
            
            Args:
                start_date: Start date for filtering
                end_date: End date for filtering
                
            Returns:
                DataFrame with condensed purchase invoice data
        """
        detailed_purchase_invoice_master = (self.get_detailed_purchase_invoice_master(
            start_date,
            end_date,
        )
        [[# temporary cause no data
                "Task ID","Reference","Remark",
                "Description","Posting Date","Site",
                "PO Reference","Supplier","City",
                "Country","Address Line 1","Address Line 2",
                "Address Line 3","Postal Code","State","Contact Person",
                "payment_terms","Posting Date","Due Date",
                "e_invoice_type","is_consolidated","is_self_billed",
                "lhdn_verify_url","time_validated","validated",
                "PO Task Ref","Quantity","Requirement Status",
                "Name","SKU","Type","UOM",
                "litre_multiplier","Gross Price (Unit)",
                "Requirement Description","discount",
                "Subtotal","Tax Code","Tax Rate",
                "Tax (Unit)","Tax (Total)",
                "Net Price (Unit)","Net Total",
            ]]
        )

        # sum_df = (detailed_purchase_invoice_master.groupby(
        #     "Reference",
        #     as_index=False,
        # ).agg({
        #         "Subtotal": "sum",
        #         "Tax (Total)": "sum",
        #         "Net Total": "sum",
        #     })
        # )

        # aggregated_purchase_invoice_payments = (
        #     self.get_table("purchasing_invoicepayment")
        #     .groupby(["task_id"])
        #     .agg(
        #         {
        #             "amount": "sum",
        #             "datetime": "last",
        #         }
        #     )
        #     .reset_index()
        #     .rename(
        #         columns={
        #             "task_id": "invoice_task_id",
        #             "amount": "Total Paid",
        #             "date": "Latest Payment Date",
        #         }
        #     )
        # )

        # condensed_purchase_invoice_master = (
        #         detailed_purchase_invoice_master.drop(
        #             columns=[
        #                 "Subtotal",
        #                 "Tax (Total)",
        #                 # "Net CN (Total)",
        #                 # "Net DN (Total)",
        #                 "Net Total",
        #             ]
        #         )
        #         .drop_duplicates(subset=["Reference"])
        #         .merge(sum_df, on="Reference")
        #         .drop(
        #             columns=[
        #                 "Quantity",
        #                 "Requirement Status",
        #                 "Name",
        #                 "SKU",
        #                 "Type",
        #                 "Gross Price (Unit)",
        #                 "Requirement Description",
        #                 "Tax Code",
        #                 "Tax Rate",
        #                 "Net Price (Unit)",
        #                 "Exemption Certificate",
        #             ]
        #         )
        #         .merge(
        #             aggregated_purchase_invoice_payments,
        #             how="left",
        #             left_on="task_id",
        #             right_on="invoice_task_id",
        #         )
        #         .drop(
        #             columns=[
        #                 "invoice_task_id",
        #             ]
        #         )
        #         .fillna(
        #             {
        #                 "Total Paid": 0,
        #                 "Latest Payment Date": "",
        #             }
        #         )
        #         .assign(
        #             Outstanding=lambda x: (
        #                 pd.to_numeric(x["Net Total"], errors="coerce") - 
        #                 pd.to_numeric(x["Total Paid"], errors="coerce")
        #             )
        #         )
        #         .assign(
        #             days_since_due=lambda x: (
        #                 datetime.today().date() - x["Due Date"]
        #             ).apply(lambda x: x.days)
        #         )
        #         .assign(
        #             days_overdue=lambda x: x["days_since_due"].where(
        #                 (x["days_since_due"] > 0) & (x["Outstanding"] > 0), 0
        #             )
        #         )
        #         .assign(
        #             overdue_category=lambda x: x["days_overdue"].apply(
        #                 self._get_overdue_category_from_days_overdue
        #             )
        #         )
        #         .drop(columns=["days_since_due"])
        #         .rename(
        #             columns={
        #                 "days_overdue": "Days Overdue",
        #                 "overdue_category": "Overdue Category",
        #             }
        #         )
        #     )

        #still no data for purchasing
        return detailed_purchase_invoice_master
    

    def get_purchasing_by_sku(self, start_date: date, end_date: date):
        """
        Get purchasing data grouped by SKU.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with sales data grouped by SKU
        """
        detailed_purchase_invoice_master = self.get_detailed_purchase_invoice_master(
            start_date,
            end_date,
        )

        purchasing_by_sku = (
            detailed_purchase_invoice_master.groupby(["SKU", "Name"])
            .agg({"Quantity": "sum", "Net Total": "sum"})
            .reset_index()
        )
            
        return purchasing_by_sku
    
    def get_purchasing_by_supplier(self, start_date: date, end_date: date):
        """
        Get purchasing data grouped by Supplier.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with sales data grouped by Supplier
        """
        detailed_purchase_invoice_master = self.get_detailed_purchase_invoice_master(
            start_date,
            end_date,
        )

        purchasing_by_supplier = (
            detailed_purchase_invoice_master.groupby(["Supplier", "Contact Person"])
            .agg({"Quantity": "sum", "Net Total": "sum"})
            .reset_index()
        )
            
        return purchasing_by_supplier
    
    def get_purchasing_by_region(self, start_date: date, end_date: date):
        """
        Get sales data grouped by SKU.

        Args:
            start_date: Start date for filtering
            end_date: End date for filtering

        Returns:
            DataFrame with sales data grouped by SKU
        """
        detailed_purchasing_invoice_master = self.get_detailed_purchase_invoice_master(
            start_date,
            end_date,
        )

        detailed_purchasing_invoice_master["Net Total"] = pd.to_numeric(
        detailed_purchasing_invoice_master["Net Total"], errors="coerce"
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

        # Apply mapping
        detailed_purchasing_invoice_master["State"] = detailed_purchasing_invoice_master["State"].map(state_mapping)

        sales_by_region = (
            detailed_purchasing_invoice_master.groupby(["State"])
            .agg({"Country": "first",
                  "Net Total": "sum",})
            .reset_index()  # Ensure "Customer" remains a column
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
    
    # def get_detailed_purchase_invoice_master_OLD( #using purchasing_purchaseorderinvoicetasklink
    #     self, start_date: date, end_date: date
    #     ):
    #     """
    #     Get detailed Purchase invoice master data.
        
    #     Args:
    #         start_date: Start date for filtering
    #         end_date: End date for filtering
            
    #     Returns:
    #         DataFrame with detailed Purchase invoice data
    #     """

    #     purchasing_purchaseorderinvoicetasklink = self.get_table(
    #         "purchasing_purchaseorderinvoicetasklink"
    #     )

    #     purchasing_invoicedetail = self.get_table("purchasing_invoicedetail")
    #     task_df = self.get_task_df_by_posting_date(
    #         "Purchase Invoice", start_date, end_date
    #     )
    #     core_taskrequirement = self.get_table("core_taskrequirement")
    #     purchasing_invoicerequirement = self.get_table("purchasing_invoicerequirement")

    #     purchase_invoice_task_df = (
    #         task_df.loc[lambda x: x["task_category"] == "PUR"]
    #         .loc[lambda x: x["task_type"] == "Invoice"]
    #         .loc[lambda x: x["Site"] == self.site_name_str]
    #         .merge(
    #             purchasing_purchaseorderinvoicetasklink,
    #             how="left",
    #             left_on="task_id",
    #             right_on="invoice_task_id",
    #         )
    #         .drop(
    #             columns=[
    #                 "invoice_task_id",
    #                 "id",
    #                 "task_type",
    #                 "task_category",
    #             ]
    #         )
    #         .drop_duplicates(subset=["task_id"])
    #         .merge(
    #             self.simplified_po_task_df,
    #             how="left",
    #             left_on="purchase_order_task_id",
    #             right_on="task_id",
    #         )
    #         .drop(
    #             columns=[
    #                 "purchase_order_task_id",
    #                 "task_id_y",
    #             ]
    #         )
    #         .rename(
    #             columns={
    #                 "task_id_x": "task_id",
    #                 "task_ref_x": "Reference",
    #                 "task_ref_y": "PO Reference",
    #             }
    #         )
    #         .merge(
    #             purchasing_invoicedetail,
    #             how="left",
    #             left_on="task_id",
    #             right_on="task_id",
    #         )
    #         .drop(
    #             columns=[
    #                 "id",
    #                 "lhdn_submission_id",
    #                 "lhdn_document_uuid",
    #                 "lhdn_document_long_id",
    #                 "jomeinvoice_uuid",
    #                 "jomeinvoice_failure_reason",
    #                 "jomeinvoice_rejected_reason",
    #                 "jomeinvoice_status",
    #             ]
    #         )
    #         .assign(due_date=lambda x: x["due_date"].fillna(x["posting_date"]))
    #         .rename(
    #             columns={
    #                 "task_remark": "Remark",
    #                 "task_description": "Description",
    #                 "posting_date": "Posting Date",
    #                 "address_city": "City",
    #                 "address_country": "Country",
    #                 "address_line0": "Address Line 1",
    #                 "address_line1": "Address Line 2",
    #                 "address_line2": "Address Line 3",
    #                 "address_postal_code": "Postal Code",
    #                 "address_state": "State",
    #                 "contact_person": "Contact Person",
    #                 "due_date": "Due Date",
    #                 "payment_term": "Payment Term Days",
    #             }
    #         )
    #         .merge(
    #             self.get_table("core_task"),
    #             how="left",
    #             left_on="purchase_order_task_id",
    #             right_on="id",
    #         )
    #         .drop(
    #             columns=[
    #                 "purchase_order_task_id",
    #                 "id",
    #                 "type_id",
    #                 "site_id",
    #                 "remark",
    #                 "description",
    #                 "created_date",
    #             ]
    #         )
    #         .rename(
    #             columns={
    #                 "ref": "PO Task Ref",
    #             }
    #         )
    #         .merge(
    #             core_taskrequirement,
    #             how="left",
    #             left_on="task_id",
    #             right_on="task_id",
    #         )
    #         .drop(columns=["location_id"])
    #         .rename(
    #             columns={
    #                 "id": "requirement_id",
    #                 "status": "Requirement Status",
    #                 "quantity": "Quantity",
    #             }
    #         )
    #         .merge(
    #             self.simplified_core_item,
    #             how="left",
    #             left_on="item_id",
    #             right_on="id"
    #         )
    #         .drop(columns=["item_id", "id", "Company"])
    #         .merge(
    #             purchasing_invoicerequirement,
    #             how="left",
    #             left_on="requirement_id",
    #             right_on="requirement_id",
    #         )
    #         .drop(
    #             columns=[
    #                 "id",
    #             ]
    #         )
    #         .rename(
    #             columns={
    #                 "unit_price": "Gross Price (Unit)",
    #                 "remark": "Requirement Description",
    #             }
    #         )
    #         .assign(
    #             subtotal=lambda line: (
    #                 line["Quantity"] * line["Gross Price (Unit)"]
    #             )
    #         )
    #         .rename(columns={"subtotal": "Subtotal"})
    #         .merge(
    #             self.simplified_core_salesservicetax,
    #             how="left",
    #             left_on="sst_id",
    #             right_on="id",
    #         )
    #         .drop(columns=["sst_id", "id"])
    #         .assign(
    #             unit_tax=lambda line: line["Gross Price (Unit)"]
    #             * line["Tax Rate"]
    #             / 100,
    #             total_tax=lambda line: line["unit_tax"] * line["Quantity"],
    #         )
    #         .rename(
    #             columns={
    #                 "unit_tax": "Tax (Unit)",
    #                 "total_tax": "Tax (Total)",
    #             }
    #         )
    #         .assign(
    #             net_unit_price=lambda line: round(
    #                 line["Gross Price (Unit)"]
    #                 + line["Tax (Unit)"],
    #                 2,
    #             )
    #         )
    #         .rename(
    #             columns={
    #                 "net_unit_price": "Net Price (Unit)",
    #             }
    #         )
    #         .assign(
    #             net_total=lambda line: (
    #                 line["Quantity"] * line["Net Price (Unit)"]
    #             )
    #         )
    #         .rename(
    #             columns={
    #                 "net_total": "Net Total",
    #             }
    #         )
    #         .assign(
    #             exemption_certificate_id=lambda line: pd.to_numeric(
    #                 line["exemption_certificate_id"], errors="coerce"
    #             )
    #         )
    #         .merge(
    #             self.simplified_core_exemptioncertificate,
    #             how="left",
    #             left_on="exemption_certificate_id",
    #             right_on="id",
    #         )
    #         .drop(columns=["exemption_certificate_id", "id"])
    #         .drop(columns=["requirement_id"])
    #         .fillna("")
    #     )
        
    #     return purchase_invoice_task_df
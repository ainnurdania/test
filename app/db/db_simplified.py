"""
Simplified database tables for easier data access.
"""
from dataclasses import dataclass

from app.db.db_core import DBCore
from app.processors.client_processor_registry import processor_registry


@dataclass
class DBSimplified(DBCore):
    """Class for simplified database table access."""

    @property
    def simplified_core_company(self):
        """Get simplified core company table."""
        _core_company = self.get_table("core_company")
        _simplified_core_company = _core_company[
            [
                "id",
                "name",
            ]
        ].rename(columns={"name": "Company"})
        return _simplified_core_company

    @property
    def simplified_core_itemtype(self):
        """Get simplified core item type table."""
        _core_itemtype = self.get_table("core_itemtype")
        _simplified_core_itemtype = _core_itemtype[
            [
                "id",
                "name",
            ]
        ].rename(columns={"name": "Type"})
        return _simplified_core_itemtype

    @property
    def simplified_core_location(self):
        """Get simplified core location table."""
        _core_location = self.get_table("core_location")
        _simplified_core_location = _core_location[
            [
                "id",
                "name",
            ]
        ].rename(columns={"name": "Location"})
        return _simplified_core_location

    @property
    def simplified_core_site(self):
        """Get simplified core site table."""
        _core_site = self.get_table("core_site")
        _simplified_core_site = _core_site[
            [
                "id",
                "name",
            ]
        ].rename(columns={"name": "Site"})
        return _simplified_core_site

    @property
    def simplified_core_salesservicetax(self):
        """Get simplified core sales service tax table."""
        _core_salesservicetax = self.get_table("core_salesservicetax")
        _simplified_core_salesservicetax = _core_salesservicetax[
            [
                "id",
                "code",
                "rate",
            ]
        ].rename(
            columns={
                "name": "Site",
                "code": "Tax Code",
                "rate": "Tax Rate",
            }
        )

        return _simplified_core_salesservicetax

    @property
    def simplified_core_exemptioncertificate(self):
        """Get simplified core exemption certificate table."""
        _core_exemptioncertificate = self.get_table(
            "core_exemptioncertificate"
        )
        _simplified_core_exemptioncertificate = _core_exemptioncertificate[
            [
                "id",
                "no",
            ]
        ].rename(
            columns={
                "no": "Exemption Certificate",
            }
        )

        return _simplified_core_exemptioncertificate

    @property
    def simplified_core_item(self):
        """Get simplified core item table."""
        _core_item = self.get_table("core_item")
        _core_uom = self.get_table("core_uom")
        _simplified_core_item = (
            _core_item[
                [
                    "id",
                    "name",
                    "sku",
                    "type_id",
                    "company_id",
                    "uom_id",
                ]
            ]
            .merge(
                self.simplified_core_company,
                how="left",
                left_on="company_id",
                right_on="id",
            )
            .drop(columns=["company_id", "id_y"])
            .rename(columns={"id_x": "id"})
            .merge(
                self.simplified_core_itemtype,
                left_on="type_id",
                right_on="id",
                how="left",
            )
            .drop(
                columns=[
                    "id_y",
                    "type_id",
                ]
            )
            .rename(
                columns={
                    "id_x": "id",
                    "name": "Name",
                    "sku": "SKU",
                }
            )
            .merge(
                _core_uom,
                how="left",
                left_on="uom_id",
                right_on="id",
            )
            .rename(
                columns={
                    "id_x": "id",
                    "uom": "UOM",
                }
            )
        )

        # Try to apply client-specific UOM conversion
        # This will call the appropriate processor's method if it exists
        conversion_result = processor_registry.call_processor_method(
            "get_corroserv_uomlitreconversion",
            self,
            _simplified_core_item["UOM"]
        )
        
        # If a processor handled the conversion
        if conversion_result is not None:
            _simplified_core_item = _simplified_core_item.assign(
                litre_multiplier=conversion_result
            )

        return _simplified_core_item.drop(
            columns=[
                "uom_id",
                "id_y",
                "type",
                "timestamp",
            ]
        )

    @property
    def simplified_sales_customer(self):
        """Get simplified sales customer table."""
        _sales_customer = self.get_table("sales_customer")
        _simplified_sales_customer = _sales_customer[
            [
                "id",
                "name",
            ]
        ].rename(columns={"name": "Customer"})
        return _simplified_sales_customer

    @property
    def simplified_sales_salesperson(self):
        """Get simplified sales salesperson table."""
        _sales_salesperson = self.get_table("sales_salesperson")
        _simplified_sales_salesperson = _sales_salesperson[
            [
                "id",
                "name",
            ]
        ].rename(columns={"name": "Salesperson"})
        return _simplified_sales_salesperson

    @property
    def simplified_purchasing_supplier(self):
        """Get simplified purchasing supplier table."""
        _purchasing_supplier = self.get_table("purchasing_supplier")
        _simplified_purchasing_supplier = _purchasing_supplier[
            [
                "id",
                "name",
            ]
        ].rename(columns={"name": "Supplier"})
        return _simplified_purchasing_supplier

    @property
    def simplified_task_df(self):
        """Get simplified task dataframe."""
        _simplified_task_df = self.get_table("core_task")[
            ["id", "ref"]
        ].rename(
            columns={
                "ref": "task_ref",
                "id": "task_id",
            }
        )

        return _simplified_task_df

    @property
    def simplified_so_task_df(self):
        """Get simplified sales order task dataframe."""
        _sales_salesorderdetail = self.get_table("sales_salesorderdetail")
        _sales_customer = self.get_table("sales_customer")

        _simplified_so_task_df = (
            self.simplified_task_df.merge(
                _sales_salesorderdetail,
                how="inner",
                left_on="task_id",
                right_on="task_id",
            )[
                [
                    "task_id",
                    "task_ref",
                    "customer_id",
                ]
            ]
            .merge(
                _sales_customer,
                how="left",
                left_on="customer_id",
                right_on="id",
            )[
                [
                    "task_id",
                    "task_ref",
                    "customer_id",
                    "name",
                    "email",
                    "phone",
                    "reg_number",
                    "tin",

                ]
            ]
            .drop(columns="customer_id")
            .rename(
                columns={
                    "name": "Customer",
                    "reg_number": "Business Registration Number",
                    "tin": "TIN",
                }
            )
        )

        return _simplified_so_task_df
    

    @property
    def simplified_po_task_df(self):
        """Get simplified sales order task dataframe."""
        _purchasing_purchaseorderdetail = self.get_table("purchasing_purchaseorderdetail")
        _purchasing_supplier = self.get_table("purchasing_supplier")

        _simplified_po_task_df = (
            self.simplified_task_df.merge(
                _purchasing_purchaseorderdetail,
                how="inner",
                left_on="task_id",
                right_on="task_id",
            )[
                [
                    "task_id",
                    "task_ref",
                    "supplier_id",
                ]
            ]
            .merge(
                _purchasing_supplier,
                how="left",
                left_on="supplier_id",
                right_on="id",
            )[
                [
                    "task_id",
                    "task_ref",
                    "supplier_id",
                    "name",
                ]
            ]
            .drop(columns="supplier_id")
            .rename(
                columns={
                    "name": "Supplier",
                }
            )
        )

        return _simplified_po_task_df
    
    @property
    def simplified_task_currency(self):
        """Get simplified core currency rate table."""
        _core_currency = self.get_table("core_currency")
        _core_taskcurrency = self.get_table("core_taskcurrency")
        _simplified_task_currency = (_core_taskcurrency.merge(
            _core_currency,
            how="inner",
            left_on="currency_id",
            right_on="id",
            )
            .drop(
                columns=[
                    "id_x",
                    "timestamp",
                    "currency_id"
                ]
            )
            .rename(
                columns={
                    "id_y": "currency_id",
                    "code": "Currency Code",
                }
            )
        )

        return _simplified_task_currency

    @property
    def simplified_task_requirement(self):
        core_taskrequirement = self.get_table("core_taskrequirement")[["task_id", "item_id", "quantity", "id"]]
        core_taskrequirementdetail = self.get_table("core_taskrequirementdetail")[["requirement_id", "batch_no", "expiry_date"]]

        _simplified_task_requirement = (
            core_taskrequirement
            .merge(core_taskrequirementdetail, left_on="id", right_on="requirement_id", how="left")
            # .drop(columns={"id"})
        )

        return _simplified_task_requirement
   
    @property
    def simplified_task_transaction(self):
        core_tasktransaction = self.get_table("core_tasktransaction")[["requirement_id", "remark", "quantity", "location_id"]].rename(columns={"remark": "item_remark"})

        _simplified_task_transaction = (
            self.simplified_task_requirement[["id"]]
            .merge(core_tasktransaction, left_on="id", right_on="requirement_id", how="left")
            .merge(self.simplified_core_location, left_on="location_id", right_on="id" )
            .drop(columns={"id_x","id_y"})
            .rename(columns={"quantity":"executed quantity"})
        )

        return _simplified_task_transaction


    @property
    def simplified_core_outbound(self):
        core_task = self.get_table("core_task")[["id", "ref", "type_id", "remark", "description"]]
        core_outboundtaskdetail = self.get_table("core_outboundtaskdetail")[["task_id", "posting_date"]]

        # Filter only outbound tasks (type_id = 6)
        core_task = core_task[core_task["type_id"] == 6]

        simplified_core_outbound = (
            core_task
            .merge(core_outboundtaskdetail, left_on="id", right_on="task_id", how="left")
            .drop(columns={"task_id"})
            .rename(columns={"id": "outbound_task_id", "ref": "outbound_ref"})
        )
        return simplified_core_outbound
   
    @property
    def simplified_core_inbound(self):
        core_task = self.get_table("core_task")[["id", "ref", "type_id", "remark", "description"]]
        core_inboundtaskdetail = self.get_table("core_inboundtaskdetail")[["task_id", "posting_date"]]

        # Filter only outbound tasks (type_id = 6)
        core_task = core_task[core_task["type_id"] == 5]

        simplified_core_inbound = (
            core_task
            .merge(core_inboundtaskdetail, left_on="id", right_on="task_id", how="left")
            .drop(columns={"task_id"})
            .rename(columns={"id": "inbound_task_id", "ref": "inbound_ref"})
        )

        return simplified_core_inbound

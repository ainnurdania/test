"""
Simplified database tables for easier data access.
"""
from dataclasses import dataclass
import polars as pl

from app.db.db_core import DBCore
from app.processor.client_processor_registry import processor_registry


@dataclass
class DBSimplified(DBCore):
    """Class for simplified database table access."""

    # ------------------------------------------------------------------
    # CORE
    # ------------------------------------------------------------------

    @property
    def simplified_core_company(self) -> pl.DataFrame:
        return (
            self.get_table("core_company")
            .select(["id", "name"])
            .rename({"name": "Company"})
        )

    @property
    def simplified_core_itemtype(self) -> pl.DataFrame:
        return (
            self.get_table("core_itemtype")
            .select(["id", "name"])
            .rename({"name": "Type"})
        )

    @property
    def simplified_core_location(self) -> pl.DataFrame:
        return (
            self.get_table("core_location")
            .select(["id", "name"])
            .rename({"name": "Location"})
        )

    @property
    def simplified_core_site(self) -> pl.DataFrame:
        return (
            self.get_table("core_site")
            .select(["id", "name"])
            .rename({"name": "Site"})
        )

    @property
    def simplified_core_salesservicetax(self) -> pl.DataFrame:
        return (
            self.get_table("core_salesservicetax")
            .select(["id", "code", "rate"])
            .rename({
                "code": "Tax Code",
                "rate": "Tax Rate",
            })
        )

    @property
    def simplified_core_exemptioncertificate(self) -> pl.DataFrame:
        return (
            self.get_table("core_exemptioncertificate")
            .select(["id", "no"])
            .rename({"no": "Exemption Certificate"})
        )

    # ------------------------------------------------------------------
    # ITEM
    # ------------------------------------------------------------------

    @property
    def simplified_core_item(self) -> pl.DataFrame:
        core_item = self.get_table("core_item")
        core_uom = self.get_table("core_uom")

        df = (
            core_item
            .select([
                "id", "name", "sku",
                "type_id", "company_id", "uom_id"
            ])
            .join(
                self.simplified_core_company,
                left_on="company_id",
                right_on="id",
                how="left"
            )
            .drop("company_id")
            # .rename({"id_right": "id"})
            .join(
                self.simplified_core_itemtype,
                left_on="type_id",
                right_on="id",
                how="left"
            )
            .drop("type_id")
            .rename({
                "name": "Name",
                "sku": "SKU",
            })
            .join(
                core_uom.select(["id", "uom"]),
                left_on="uom_id",
                right_on="id",
                how="left"
            )
            .rename({"uom": "UOM"})
        )

        # Optional Corroserv conversion
        conversion = processor_registry.call_processor_method(
            "get_corroserv_uomlitreconversion",
            self,
            df["UOM"]
        )

        if conversion is not None:
            df = df.with_columns(
                pl.Series("litre_multiplier", conversion)
            )

        return df.drop(["uom_id"])

    # ------------------------------------------------------------------
    # SALES
    # ------------------------------------------------------------------

    @property
    def simplified_sales_customer(self) -> pl.DataFrame:
        return (
            self.get_table("sales_customer")
            .select(["id", "name"])
            .rename({"name": "Customer"})
        )

    @property
    def simplified_sales_salesperson(self) -> pl.DataFrame:
        return (
            self.get_table("sales_salesperson")
            .select(["id", "name"])
            .rename({"name": "Salesperson"})
        )

    # ------------------------------------------------------------------
    # PURCHASING
    # ------------------------------------------------------------------

    @property
    def simplified_purchasing_supplier(self) -> pl.DataFrame:
        return (
            self.get_table("purchasing_supplier")
            .select(["id", "name"])
            .rename({"name": "Supplier"})
        )

    # ------------------------------------------------------------------
    # TASK HELPERS
    # ------------------------------------------------------------------

    @property
    def simplified_task_df(self) -> pl.DataFrame:
        return (
            self.get_table("core_task")
            .select(["id", "ref"])
            .rename({
                "id": "task_id",
                "ref": "task_ref",
            })
        )

    @property
    def simplified_so_task_df(self) -> pl.DataFrame:
        return (
            self.simplified_task_df
            .join(
                self.get_table("sales_salesorderdetail")
                .select(["task_id", "customer_id"]),
                on="task_id",
                how="inner"
            )
            .join(
                self.get_table("sales_customer"),
                left_on="customer_id",
                right_on="id",
                how="left"
            )
            .select([
                "task_id",
                "task_ref",
                pl.col("name").alias("Customer"),
                pl.col("reg_number").alias("Business Registration Number"),
                "email",
                "phone",
                "tin",
            ])
        )

    @property
    def simplified_po_task_df(self) -> pl.DataFrame:
        return (
            self.simplified_task_df
            .join(
                self.get_table("purchasing_purchaseorderdetail")
                .select(["task_id", "supplier_id"]),
                on="task_id",
                how="inner"
            )
            .join(
                self.get_table("purchasing_supplier"),
                left_on="supplier_id",
                right_on="id",
                how="left"
            )
            .select([
                "task_id",
                "task_ref",
                pl.col("name").alias("Supplier"),
            ])
        )

    @property
    def simplified_task_currency(self) -> pl.DataFrame:
        return (
            self.get_table("core_taskcurrency")
            .join(
                self.get_table("core_currency"),
                left_on="currency_id",
                right_on="id",
                how="inner"
            )
            .select([
                "task_id",
                pl.col("id").alias("currency_id"),
                pl.col("code").alias("Currency Code"),
            ])
        )

    # ------------------------------------------------------------------
    # TRANSACTIONS
    # ------------------------------------------------------------------

    @property
    def simplified_task_requirement(self) -> pl.DataFrame:
        return (
            self.get_table("core_taskrequirement")
            .select(["task_id", "item_id", "quantity", "id"])
            .join(
                self.get_table("core_taskrequirementdetail")
                .select(["requirement_id", "batch_no", "expiry_date"]),
                left_on="id",
                right_on="requirement_id",
                how="left"
            )
        )

    @property
    def simplified_task_transaction(self) -> pl.DataFrame:
        return (
            self.simplified_task_requirement
            .select(["id"])
            .join(
                self.get_table("core_tasktransaction")
                .select(["requirement_id", "quantity", "location_id", "remark"]),
                left_on="id",
                right_on="requirement_id",
                how="left"
            )
            .join(
                self.simplified_core_location,
                left_on="location_id",
                right_on="id",
                how="left"
            )
            .select([
                "Location",
                pl.col("quantity").alias("executed quantity"),
                pl.col("remark").alias("item_remark"),
            ])
        )

"""Database masters module."""
from dataclasses import dataclass
import polars as pl

from app.db.db_simplified import DBSimplified


@dataclass
class DBMasters(DBSimplified):
    """Class for master data retrieval methods (Polars)."""

    # --------------------------------------------------
    # Item Master
    # --------------------------------------------------
    def get_item_master(self) -> pl.DataFrame:
        core_item = self.get_table("core_item")
        core_uom = self.get_table("core_uom")

        formatted_core_item = (
            core_item
            .drop([
                "id",
                "uuid",
                "size",
                "parent_item_id",
                "uom2",
                "timestamp",
                "uom_obm",
            ])
            .rename({
                "name": "Name",
                "sku": "SKU",
                "status": "Status",
                "classification_code": "Classification Code",
                "tax_type": "Tax Type",
            })
            .join(
                self.simplified_core_company,
                left_on="company_id",
                right_on="id",
                how="left",
            )
            .drop(["company_id", "id"])
            .filter(pl.col("Company") == self.company_name_str)
            .join(
                self.simplified_core_itemtype,
                left_on="type_id",
                right_on="id",
                how="left",
            )
            .rename({"Type": "Item Type"})
            .drop(["type_id", "id"])
            .join(
                core_uom,
                left_on="uom_id",
                right_on="id",
                how="left",
            )
            .drop(["uom_id", "id", "timestamp"])
            .rename({
                "uom": "UOM",
                "type": "UOM Type",
            })
        )

        return formatted_core_item

    # --------------------------------------------------
    # Inventory Master
    # --------------------------------------------------
    def get_inventory_master(self) -> pl.DataFrame:
        core_inventory = self.get_table("core_inventory")

        formatted_core_inventory = (
            core_inventory
            .select([
                "item_id",
                "location_id",
                "quantity",
            ])
            .join(
                self.simplified_core_item,
                left_on="item_id",
                right_on="id",
                how="left",
            )
            .filter(pl.col("Company") == self.company_name_str)
            .drop(["item_id", "id"])
            .join(
                self.simplified_core_location,
                left_on="location_id",
                right_on="id",
                how="left",
            )
            .drop(["location_id", "id"])
            .rename({
                "name": "Item",
                "quantity": "Quantity Inventory",
                "identifier": "Identifier",
            })
            .filter(pl.col("Quantity Inventory") != 0)
        )

        # Move "Quantity Inventory" to the end
        ordered_cols = (
            [c for c in formatted_core_inventory.columns if c != "Quantity Inventory"]
            + ["Quantity Inventory"]
        )

        return formatted_core_inventory.select(ordered_cols)

    # --------------------------------------------------
    # Location Master
    # --------------------------------------------------
    def get_location_master(self) -> pl.DataFrame:
        core_location = self.get_table("core_location")

        formatted_core_location = (
            core_location
            .drop(["id", "uuid", "timestamp", "type"])
            .rename({"name": "Location"})
            .join(
                self.simplified_core_site,
                left_on="site_id",
                right_on="id",
                how="left",
            )
            .drop(["site_id", "id"])
            .filter(pl.col("Site") == self.site_name_str)
        )

        return formatted_core_location

    # --------------------------------------------------
    # Customer Master
    # --------------------------------------------------
    def get_customer_master(self) -> pl.DataFrame:
        sales_customer = self.get_table("sales_customer")
        core_currency = self.get_table("core_currency")

        formatted_currency = core_currency.drop("timestamp")

        # LHDN state mapping
        state_mapping = {
            "01": "JOHOR",
            "02": "KEDAH",
            "03": "KELANTAN",
            "04": "MELAKA",
            "05": "NEGERI SEMBILAN",
            "06": "PAHANG",
            "07": "PULAU PINANG",
            "08": "PERAK",
            "09": "PERLIS",
            "10": "SELANGOR",
            "11": "TERENGGANU",
            "12": "SABAH",
            "13": "SARAWAK",
            "14": "WILAYAH PERSEKUTUAN KUALA LUMPUR",
            "15": "WILAYAH PERSEKUTUAN LABUAN",
            "16": "WILAYAH PERSEKUTUAN PUTRAJAYA",
            "17": "NOT APPLICABLE",
        }

        if self.site_name_str == "SCI HQ":
            formatted_customer = sales_customer.drop([
                "id",
                "column27",
                "column28",
                "sst_id",
                "timestamp",
            ])
        else:
            formatted_customer = sales_customer.drop([
                "id",
                "sst_id",
            ])

        formatted_customer = (
            formatted_customer
            .rename({
                "name": "Customer",
                "email": "Email",
                "phone": "Phone Number",
                "reg_number": "Registration Number",
                "contact_person": "Contact Person",
                "contact_position": "Contact Position",
                "relationship": "Relationship",
                "tier": "Tier",
                "address_city": "City",
                "address_country": "Country",
                "address_line0": "Address Line 0",
                "address_line1": "Address Line 1",
                "address_line2": "Address Line 2",
                "address_postal_code": "Postal Code",
                "address_state": "State",
                "msic_code": "MSIC Code",
                "office_contact": "Office Contact",
                "registration_document_type": "Registration Document Type",
                "tin": "Tax Identification Number",
                "credit_limit": "Credit Limit",
                "no": "Customer Number",
                "default_payment_term_days": "Default Payment Term (Days)",
            })
            .join(
                self.simplified_core_company,
                left_on="company_id",
                right_on="id",
                how="left",
            )
            .drop(["company_id", "id"])
            .filter(pl.col("Company") == self.company_name_str)
            .drop("Company")
            .join(
                formatted_currency,
                left_on="currency_id",
                right_on="id",
                how="left",
            )
            .drop(["currency_id", "id"])
            .rename({"code": "Currency"})
            .join(
                self.simplified_sales_salesperson,
                left_on="primary_salesperson_id",
                right_on="id",
                how="left",
            )
            .drop(["primary_salesperson_id", "id"])
            .with_columns(
                pl.col("State")
                .replace(state_mapping)
            )
        )

        return formatted_customer


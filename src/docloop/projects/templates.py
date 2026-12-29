"""Ready-made field sets."""

from docloop.projects.fields import FieldDef

_LINE_ITEMS = FieldDef(
    name="line_items",
    type="list",
    description="One entry per product or service, in page order, without totals or tax.",
    columns=[
        FieldDef(name="description", description="Item name as printed"),
        FieldDef(name="quantity", type="number"),
        FieldDef(name="unit_price", type="number", description="Price of one unit, if printed"),
        FieldDef(name="amount", type="number", description="Total for this line"),
    ],
)

TEMPLATES: dict[str, list[FieldDef]] = {
    "invoice": [
        FieldDef(
            name="vendor", required=True, description="Company issuing the invoice (the seller)"
        ),
        FieldDef(name="customer", description="Company or person being billed"),
        FieldDef(
            name="invoice_number",
            required=True,
            description="Invoice identifier, not the order number",
        ),
        FieldDef(
            name="invoice_date",
            type="date",
            required=True,
            description="Date the invoice was issued",
        ),
        FieldDef(name="due_date", type="date", description="Date payment is due"),
        FieldDef(
            name="currency", description="Three-letter code, never a symbol: € is EUR, £ is GBP"
        ),
        FieldDef(name="subtotal", type="number", description="Amount before tax"),
        FieldDef(name="tax", type="number", description="Total tax amount, not the percentage"),
        FieldDef(
            name="total",
            type="number",
            required=True,
            description="Final amount to pay, including tax",
        ),
        _LINE_ITEMS,
    ],
    "receipt": [
        FieldDef(name="merchant", required=True, description="Shop or restaurant name"),
        FieldDef(name="date", type="date", description="Date of purchase"),
        FieldDef(name="subtotal", type="number", description="Amount on the subtotal or net line"),
        FieldDef(
            name="tax",
            type="number",
            description="Tax amount, not the percentage. May be labelled VAT, GST, HST, PPN or PB1",
        ),
        FieldDef(
            name="total",
            type="number",
            required=True,
            description="Amount on the total line. The payment and change lines come after it",
        ),
        FieldDef(
            name="line_items",
            type="list",
            description="Every product bought, even if there is only one. Sizes, options and notes "
            "printed under a product are part of it, not separate entries. Leave out totals, "
            "discounts, tax and payments",
            columns=[
                FieldDef(name="description", description="Product name"),
                FieldDef(name="quantity", type="number"),
                FieldDef(name="unit_price", type="number", description="Price of one, if printed"),
                FieldDef(
                    name="amount",
                    type="number",
                    description="Price in the last column on the product's line, without multiplying",
                ),
            ],
        ),
    ],
}

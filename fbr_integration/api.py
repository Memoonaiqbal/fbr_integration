import frappe
import json
import requests

@frappe.whitelist()
def post_sales_invoice(invoice_name):
    """Send Sales Invoice to FBR (strict FBR JSON format)"""

    # --- Get Docs ---
    doc = frappe.get_doc("Sales Invoice", invoice_name)
    customer = frappe.get_doc("Customer", doc.customer)
    company = frappe.get_doc("Company", doc.company)

    # --- Buyer NTN / CNIC logic (from old code) ---
    buyer_ntn_cnic = ""
    if customer.customer_type == "Company" and customer.tax_id:
        buyer_ntn_cnic = customer.tax_id
    elif customer.customer_type == "Individual" and getattr(customer, "custom_nic", ""):
        buyer_ntn_cnic = customer.custom_nic

    # --- Invoice Header (FBR required fields only) ---
    payload = {
        "invoiceType": doc.custom_invoice_type or "Sale Invoice",
        "invoiceDate": str(doc.posting_date),
        "sellerNTNCNIC": company.tax_id,
        "sellerBusinessName": company.company_name,
        "sellerProvince": getattr(company, "province", ""),   # custom field in Company
        "sellerAddress": getattr(company, "address", ""),     # custom field in Company
        "buyerNTNCNIC": buyer_ntn_cnic,
        "buyerBusinessName": doc.customer_name,
        "buyerProvince": getattr(customer, "province", ""),  # custom field in Customer
        "buyerAddress": getattr(customer, "address", ""),    # custom field in Customer
        "buyerRegistrationType": doc.custom_buyer_registration_type,
        "invoiceRefNo": doc.name,   # ERPNext invoice name as reference
        "scenarioId": "SN001",      # required in sandbox, optional in prod
        "items": []
    }

    # --- Items (FBR required fields only) ---
    for d in doc.items:
        payload["items"].append({
            "hsCode": getattr(d, "custom_hs_code", ""),  # custom field in Item
            "productDescription": d.item_name,
            "rate": f"{getattr(d, 'tax_rate', 0)}%",
            "uoM": d.stock_uom,
            "quantity": d.qty,
            "totalValues": 0,
            "valueSalesExcludingST": d.amount,
            "fixedNotifiedValueOrRetailPrice": 0,
            "salesTaxApplicable": round(d.amount * getattr(d, "tax_rate", 0) / 100, 2),
            "salesTaxWithheldAtSource": 0,
            "extraTax": "",
            "furtherTax": 0,
            "sroScheduleNo": "",
            "fedPayable": 0,
            "discount": getattr(d, "discount_amount", 0),
            "saleType": "Goods at standard rate (default)",
            "sroItemSerialNo": ""
        })

    # Debug log (keep full payload for testing)
    frappe.log_error(json.dumps(payload, indent=2), "FBR Payload Debug")

    # --- Send to FBR API ---
    url = "https://gw.fbr.gov.pk/imsp/v1/api/Invoice"  # official endpoint
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer YOUR_FBR_API_TOKEN"  # replace with real token
    }

    try:
        response = requests.post(url, headers=headers, data=json.dumps(payload))
        if response.status_code == 200:
            resp_json = response.json()
            doc.db_set("fbr_status", "Sent")
            doc.db_set("fbr_response", json.dumps(resp_json, indent=2))
            return {"status": "success", "response": resp_json}
        else:
            doc.db_set("fbr_status", "Failed")
            doc.db_set("fbr_response", response.text)
            return {"status": "error", "response": response.text}
    except Exception as e:
        doc.db_set("fbr_status", "Failed")
        doc.db_set("fbr_response", str(e))
        return {"status": "error", "response": str(e)}

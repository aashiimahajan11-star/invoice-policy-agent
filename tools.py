from policy import MAX_LINE_AMOUNT, PO_REQUIRED_OVER , APPROVED_VENDORS

def check_line_amount_limit(description:str,line_total:float)-> dict:
    if line_total> MAX_LINE_AMOUNT:
        return{
            "passed" : False,
            "rule": "max_line_amount",
            "reason" : f"Line '{description}' is €{line_total:.2f}, which exceeds the €{MAX_LINE_AMOUNT:.2f} per-line limit. Needs manager approval."
        }
    return{
            "passed" : True,
            "rule": "max_line_amount",
            "reason" : f"Line '{description}' is €{line_total:.2f}, within the €{MAX_LINE_AMOUNT:.2f} per-line limit. No manager approval needed."
        }


def check_po_required(total_amount:float,po_reference)->dict:
    if total_amount > PO_REQUIRED_OVER and not po_reference:
        return {
            "passed": False,
            "rule": "po_required",
            "reason": f"Invoice total €{total_amount:.2f} exceeds €{PO_REQUIRED_OVER:.2f} but no PO reference was provided."
        }
    if total_amount > PO_REQUIRED_OVER and po_reference:
        return {
            "passed": True,
            "rule": "po_required",
            "reason": f"Invoice total €{total_amount:.2f} requires a PO; reference '{po_reference}' is present."
        }
    return {
        "passed": True,
        "rule": "po_required",
        "reason": f"Invoice total €{total_amount:.2f} is below the €{PO_REQUIRED_OVER:.2f} threshold; no PO required."
    }



def check_vendor_approved(vendor_name: str) -> dict:
    if vendor_name in APPROVED_VENDORS:
        return {
            "passed": True,
            "rule": "vendor_approved",
            "reason": f"Vendor '{vendor_name}' is on the approved supplier list."
        }
    return {
        "passed": False,
        "rule": "vendor_approved",
        "reason": f"Vendor '{vendor_name}' is NOT on the approved supplier list. Needs supplier onboarding review."
    }

def search_policy(query: str, k: int = 3) -> dict:
    """Retrieve the policy sections most relevant to a question.

    Unlike the checks above, this does not pass or fail anything: it gives the
    agent the policy text to reason over and cite (passed is None).
    """
    from retrieval import get_index

    k = max(1, min(int(k), 5))
    results = get_index().search(query, k=k)
    return {
        "passed": None,
        "rule": "policy_search",
        "query": query,
        "results": results,
        "reason": (
            f"Found {len(results)} relevant policy section(s): " + ", ".join(r["section_id"] for r in results)
            if results
            else "No policy section matched this query. Do not invent a rule; flag for human review instead."
        ),
    }

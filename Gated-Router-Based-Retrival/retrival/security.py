'''

Example authenticated principal:
principal = {    "user_id": "user-101",    "tenant_id": "bank-01",    "allowed_classifications": [        "PUBLIC",        "INTERNAL"    ],    
"allowed_departments": [        "Operations",        "Compliance"    ]}



A document's metadata might look like this:
{    "source": "aml_policy_2025.pdf",    "tenant_id": "bank-01",    "department": "Compliance",    "classification": "INTERNAL",   
 "year": 2025,    "chunk_id": "aml-2025-001"}



The filter is an example of a Chroma-style metadata filter. Adapt the expression to the vector database you deploy.
 Also enforce access at the database/API layer where possible, not just through application-side filtering.

'''


def build_chroma_filter(
    principal,
    requested_year=None,
    requested_department=None
):

    # These values come from authenticated application context.
    # Never accept the user's identity or allowed departments
    # directly from an LLM-generated routing plan.


    clauses = [
        {
            "tenant_id": principal["tenant_id"]
        },
        {
            "classification": {
                "$in": principal["allowed_classifications"]
            }
        }
    ]

    # Optional query constraints
    if requested_year is not None:
        clauses.append({
            "year": requested_year
        })

    if requested_department is not None:

        if requested_department not in (
            principal["allowed_departments"]
        ):
            raise PermissionError(
                "Department access denied"
            )

        clauses.append({
            "department": requested_department
        })

    return {
        "$and": clauses
    }
"""Purge expired buyer links and age out private notes for one merchant."""
import argparse

from platform_data import tenant_connection
from records import audit


def purge(tenant, days):
    if days < 1:
        raise ValueError("Specify at least one day of retention")
    with tenant_connection(tenant, writable=True) as db:
        links = db.execute("DELETE FROM buyer_links WHERE tenant_id=? AND expires<=now()", (tenant,)).rowcount
        notes = db.execute("""UPDATE buyer_cases SET note=NULL WHERE tenant_id=? AND note IS NOT NULL
            AND created_at<now()-make_interval(days => ?)""", (tenant, days)).rowcount
        audit(db, tenant, "retention-job", "buyer_retention", reference=f"{links} links, {notes} notes")
    return links, notes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True)
    parser.add_argument("--days", type=int, required=True)
    args = parser.parse_args()
    print("Expired links and cleared notes", purge(args.tenant, args.days))

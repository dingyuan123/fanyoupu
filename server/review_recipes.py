"""Local operator review. No publication endpoint is exposed to clients."""
import argparse
from getpass import getpass
import os

from .app import generated, main
from .app.storage import LOCAL_POSTGRES


def review():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--postgres", action="store_true")
    parser.add_argument("--publish", metavar="ID")
    args = parser.parse_args()
    if args.postgres:
        main.POSTGRES_DSN = main.POSTGRES_DSN or LOCAL_POSTGRES
        if not os.getenv("PGPASSWORD"):
            os.environ["PGPASSWORD"] = getpass("PostgreSQL password: ")
    with main.db() as conn:
        rows = conn.execute("SELECT id, name, body FROM generated_recipes WHERE owner_id IS NOT NULL").fetchall()
    for row in rows:
        if not args.publish:
            print(row["id"], row["name"])
        elif row["id"] == args.publish:
            print(generated.parse(row["body"], row["name"]).model_dump_json(indent=2))
            if input("已核对来源、内容、用量和步骤，确认公开请输入 PUBLISH：") == "PUBLISH":
                with main.db(True) as conn:
                    generated.publish(conn, args.publish)
                print("已收录到公共菜谱库")
            return
    if args.publish:
        parser.error("找不到待审核菜谱")


if __name__ == "__main__":
    review()

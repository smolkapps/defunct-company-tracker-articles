"""Read-only SQLite query over regenerated in-memory analysis tables."""
import csv,sys
from extract import rebuild
if len(sys.argv)!=2:raise SystemExit('Usage: python3 scripts/query.py "SELECT outcome,count(*) FROM records GROUP BY outcome"')
db,_=rebuild();db.execute('PRAGMA query_only=ON');cur=db.execute(sys.argv[1]);w=csv.writer(sys.stdout,lineterminator='\n');w.writerow([v[0] for v in cur.description]);w.writerows(cur)

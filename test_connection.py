from config.settings import settings
print(f"Config OK: {settings.SQL_SERVER}/{settings.SQL_DATABASE}")

from utils.db import khoi_tao_ket_noi_sql
conn = khoi_tao_ket_noi_sql()
print("SQL Server OK")

from utils.dedup import load_bloom_filter
bf = load_bloom_filter()
print("BloomFilter OK")

from adapters.adapter_registry import load_adapter
adapter = load_adapter("travel_com_vn")
print(f"Adapter OK: {adapter.SOURCE_NAME if adapter else 'None'}")

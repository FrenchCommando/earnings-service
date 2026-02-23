import os

port_number = int(os.environ.get("EARNINGS_PORT", "5001"))
refresh_hour = int(os.environ.get("EARNINGS_REFRESH_HOUR", "6"))
refresh_minute = int(os.environ.get("EARNINGS_REFRESH_MINUTE", "0"))

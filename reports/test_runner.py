from django.db import connections
from django.test.runner import DiscoverRunner


class ReportsTestRunner(DiscoverRunner):
    def setup_databases(self, **kwargs):
        default = connections["default"]
        default.close()
        default.settings_dict.setdefault("OPTIONS", {})["options"] = "-c search_path=public"
        return super().setup_databases(**kwargs)

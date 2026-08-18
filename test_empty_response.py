class ImpactSimulator:
    def _empty_response(target: dict, warning: str = "") -> dict:
        return {}

    def run(self):
        return self._empty_response({"value": "a"}, warning="test")

try:
    ImpactSimulator().run()
except Exception as e:
    import traceback
    traceback.print_exc()

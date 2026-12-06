
# ruleid: python-application-no-presentation-dependencies

# ruleid: python-application-no-infrastructure-dependencies



from pr_auto_reviewer.application.ports.inbound.example_port import ExamplePort


class ValidService(ExamplePort):
    def execute(self, request: object) -> object:
        return request

    def _internal(self) -> None:
        pass


class InvalidService(ExamplePort):
    def execute(self, request: object) -> object:
        return request

    # ruleid: python-application-service-public-api-execute-only
    def inspect(self) -> None:
        pass

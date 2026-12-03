from pr_auto_reviewer.domain.value_objects.code_review import CodeReview

# ruleid: python-application-no-presentation-dependencies
from pr_auto_reviewer.presentation.cli import runner

# ruleid: python-application-no-infrastructure-dependencies
from pr_auto_reviewer.infrastructure.templates.conversation_renderers import ConversationRenderer

from pr_auto_reviewer.domain.entities.pull_request import PullRequest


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

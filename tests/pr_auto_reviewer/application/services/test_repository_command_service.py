from pr_auto_reviewer.application.services.repository_command_service import (
    RepositoryCommandService,
)


class TestRepositoryCommandService:
    def test_execute_interprets_caller_supplied_shell_separator(self) -> None:
        service = RepositoryCommandService()
        command = "printf first; printf second"

        output = service.execute(command)

        assert output == "firstsecond"

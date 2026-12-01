import subprocess


class RepositoryCommandService:
    """Execute commands requested by review tooling."""

    def execute(self, command: str) -> str:
        """Run a command and return its standard output."""
        completed = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            check=True,
            text=True,
        )
        return completed.stdout

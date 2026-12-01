from pathlib import Path


class TestApplicationServicesLayout:
    def test_services_directory_has_no_nested_packages(self) -> None:
        project_root = Path(__file__).resolve().parents[4]
        services = project_root / "src" / "pr_auto_reviewer" / "application" / "services"
        nested_directories = [
            path.name
            for path in services.iterdir()
            if path.is_dir() and path.name != "__pycache__"
        ]

        assert nested_directories == []

import json

from core.project_reader import read_project_context


def test_reads_stack_signals_from_the_requested_directory(tmp_path):
    (tmp_path / "README.md").write_text("# Notebook CLI\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "notebook-cli", "version": "2.4.1"}),
        encoding="utf-8",
    )
    (tmp_path / ".github").mkdir()

    context = read_project_context(str(tmp_path))

    assert context["project_name"] == "notebook-cli"
    assert context["readme_content"] == "# Notebook CLI\n"
    assert "JS/TS project: notebook-cli v2.4.1" in context["tech_stack"]
    assert "GitHub Actions CI" in context["tech_stack"]
    assert "package.json name: notebook-cli (v2.4.1)" in context["package_info"]


def test_empty_directory_returns_minimal_context(tmp_path):
    context = read_project_context(str(tmp_path))

    assert context["project_name"] == tmp_path.name
    assert context["readme_content"] == ""
    assert context["tech_stack"] == ""
    assert context["package_info"] == ""

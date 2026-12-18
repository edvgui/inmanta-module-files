"""
Copyright 2026 Guillaume Everarts de Velp

Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.

Contact: edvgui@gmail.com
"""

import json
import pathlib

import pytest
import pytest_inmanta.plugin

import inmanta.references

CONTENT = 'std::create_environment_reference("LAZY_CONTENT")'


@pytest.mark.skipif(
    not hasattr(inmanta.references, "get_value"),
    reason="Lazy references require inmanta-core>=21",
)
@pytest.mark.parametrize(
    ("entity", "attributes"),
    [
        ("files::TextFile", f"content={CONTENT}"),
        (
            "files::SystemdUnitFile",
            f"service=files::systemd_unit::Service(exec_start={CONTENT})",
        ),
        (
            "files::JsonFile",
            f"""
            values=[
                files::json::Object(
                    path="a",
                    operation=files::replace,
                    value={{"b": {CONTENT}}},
                ),
            ],
            """,
        ),
    ],
)
def test_lazy_content(
    project: pytest_inmanta.plugin.Project,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    entity: str,
    attributes: str,
) -> None:
    """
    The content of a file is a lazy reference: it is resolved to compare it to
    the current content of the file, and never when the file is purged.
    """
    file = tmp_path / "file"

    def compile(purged: bool) -> None:
        project.compile(
            f"""
                import mitogen
                import files
                import files::json
                import files::systemd_unit
                import std

                host = std::Host(
                    name="localhost",
                    os=std::linux,
                    via=mitogen::Local(),
                )

                {entity}(
                    host=host,
                    path={repr(str(file))},
                    purged={str(purged).lower()},
                    {attributes}
                )
            """,
            no_dedent=False,
        )

    monkeypatch.setenv("LAZY_CONTENT", "test")
    compile(purged=False)
    assert project.dryrun_resource(entity)
    project.deploy_resource(entity)
    assert file.is_file()
    assert "test" in file.read_text()
    assert not project.dryrun_resource(entity)

    # The reference can't be resolved anymore, it must not be needed
    # to delete the file
    monkeypatch.delenv("LAZY_CONTENT")
    compile(purged=True)
    assert project.dryrun_resource(entity)
    project.deploy_resource(entity)
    assert not file.exists()
    assert not project.dryrun_resource(entity)


@pytest.mark.skipif(
    not hasattr(inmanta.references, "get_value"),
    reason="Lazy references require inmanta-core>=21",
)
def test_lazy_removed_json_value(
    project: pytest_inmanta.plugin.Project,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    The value of a removed json path is never used, its references are never
    resolved.
    """
    file = tmp_path / "file.json"
    monkeypatch.delenv("LAZY_CONTENT", raising=False)
    project.compile(
        f"""
            import mitogen
            import files
            import files::json
            import std

            host = std::Host(
                name="localhost",
                os=std::linux,
                via=mitogen::Local(),
            )

            files::JsonFile(
                host=host,
                path={repr(str(file))},
                values=[
                    files::json::Object(
                        path="a",
                        operation=files::replace,
                        value={{"b": "test"}},
                    ),
                    files::json::Object(
                        path="c",
                        operation=files::remove,
                        value={{"d": {CONTENT}}},
                    ),
                ],
            )
        """,
        no_dedent=False,
    )

    assert project.dryrun_resource("files::JsonFile")
    project.deploy_resource("files::JsonFile")
    assert json.loads(file.read_text()) == {"a": {"b": "test"}}
    assert not project.dryrun_resource("files::JsonFile")

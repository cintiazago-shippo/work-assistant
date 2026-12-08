from work_assistant.app.openapi_export import openapi_schema


def test_schema_lists_the_api_with_stable_operation_ids() -> None:
    schema = openapi_schema()

    assert schema["paths"]["/api/v1/health"]["get"]["operationId"] == "getHealth"
    assert schema["paths"]["/api/v1/events/stream"]["get"]["operationId"] == "streamEvents"


def test_example_module_is_not_part_of_the_real_api() -> None:
    assert not any("bookmarks" in path for path in openapi_schema()["paths"])


def test_every_operation_has_an_operation_id() -> None:
    """The generated client is easier to use and review with explicit ids."""
    for path, methods in openapi_schema()["paths"].items():
        for method, operation in methods.items():
            assert "operationId" in operation, f"{method.upper()} {path} has no operation_id"


def test_errors_are_documented_as_problem_details() -> None:
    schema = openapi_schema()

    default = schema["paths"]["/api/v1/health"]["get"]["responses"]["default"]
    assert "application/problem+json" in default["content"]
    assert set(schema["components"]["schemas"]["Problem"]["required"]) == {
        "type",
        "title",
        "status",
        "code",
    }

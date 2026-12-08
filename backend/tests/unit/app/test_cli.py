from work_assistant.app.cli import parse_args


def test_parse_args_defaults() -> None:
    args = parse_args([])

    assert args.port is None
    assert args.token is None
    assert args.reload is False


def test_parse_args_port_and_reload() -> None:
    args = parse_args(["--port", "9000", "--reload"])

    assert args.port == 9000
    assert args.reload is True

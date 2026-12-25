import reflex as rx
from .state import AppState


def index() -> rx.Component:
    return rx.box(
        rx.vstack(
            rx.heading("YAMASHISHI LAB (Reflex)", size="6", color="#38bdf8"),
            rx.text(AppState.status_text, color="#e2e8f0"),
            rx.button(
                "動作テスト",
                on_click=AppState.test_click,
                color_scheme="cyan",
            ),
            spacing="4",
            align="center",
        ),
        background="#070b14",
        min_height="100vh",
        padding="24px",
    )


app = rx.App(
    theme=rx.theme(appearance="dark", accent_color="cyan")
)
app.add_page(index, route="/", title="YAMASHISHI LAB")

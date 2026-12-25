import reflex as rx


class AppState(rx.State):
    # ログイン情報（ブラウザの保存領域に自動で記憶される）
    auth_user: str = rx.LocalStorage("", name="yamashishi_auth_u")

    # 画面に表示するテスト用データ
    status_text: str = "待機中"
    count: int = 0

    def test_click(self):
        """ボタンを押した時だけ、ここが動く"""
        self.count += 1
        self.status_text = f"正常に動作中（{self.count}回タップ）"

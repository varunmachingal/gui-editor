# Minimal text editor client for the socket canvas API.

import socket
import threading


CHAR_WIDTH = 8
LINE_HEIGHT = 14
FONT_COLOR = "#000000"
CURSOR_COLOR = "#00ff00"
CURSOR_WIDTH = 2
HINT_TEXT = "Start typing to edit..."
HINT_COLOR = "#888888"
CANVAS_BG = "#ffffff"


class TextEditorClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 5005) -> None:
        self.host = host
        self.port = port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.buffer = [""]
        self.cursor_row = 0
        self.cursor_col = 0
        self.running = True
        self.lock = threading.Lock()
        self.canvas_width = 800
        self.canvas_height = 600
        self.ctrl_pressed = False
        self.drawing_mode = False
        self.drag_start = None

    def connect(self) -> None:
        self.sock.connect((self.host, self.port))
        listener = threading.Thread(target=self._listen, daemon=True)
        listener.start()

        with self.lock:
            self._render()

        try:
            # Keep the main thread alive while the listener runs.
            while self.running:
                listener.join(timeout=0.25)
        except KeyboardInterrupt:
            self.stop()

    def stop(self) -> None:
        with self.lock:
            if not self.running:
                return
            self.running = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()

    def _listen(self) -> None:
        buffer = ""
        try:
            while self.running:
                chunk = self.sock.recv(1024)
                if not chunk:
                    break
                decoded = chunk.decode()
                if not decoded:
                    continue
                buffer += chunk.decode()
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    print(f"CLIENT: received -> {line}")
                    if line:
                        self._handle_event(line.strip())
        finally:
            self.stop()

    def _handle_event(self, message: str) -> None:
        event, _, args = message.partition(",")
        if event == "keydown":
            self._handle_keydown(args)
        elif event == "keyup":
            self._handle_keyup(args)
        elif event == "mousedown":
            self._handle_mousedown(args)
        elif event == "mouseup":
            self._handle_mouseup(args)
        elif event == "mousemove":
            self._handle_mousemove(args)
        elif event == "resize":
            self._handle_resize(args)

    def _handle_keydown(self, key: str) -> None:
        if not key:
            return

        print(f"CLIENT: keydown '{key}', ctrl_pressed: {self.ctrl_pressed}, drawing_mode: {self.drawing_mode}")

        with self.lock:
            if key == "LeftControl" or key == "RightControl" or key == "Control_L" or key == "Control_R":
                print("CLIENT: ctrl pressed")
                self.ctrl_pressed = True
                # Don't render when just pressing Ctrl in drawing mode
                if self.drawing_mode:
                    return
            elif key == "Return":
                self._insert_newline()
            elif key == "BackSpace":
                self._backspace()
            elif key == "Left":
                self._move_left()
            elif key == "Right":
                self._move_right()
            elif key == "Up":
                self._move_up()
            elif key == "Down":
                self._move_down()
            elif key == "space":
                self._insert_character(" ")
            elif key == "c" and self._is_ctrl_pressed() and not self.drawing_mode:
                print("CLIENT: sending clear command")
                self._send_command("clear")
                # Also clear our text buffer
                self.buffer = [""]
                self.cursor_row = 0
                self.cursor_col = 0
            elif key == "d" and self._is_ctrl_pressed():
                print("CLIENT: toggling drawing mode")
                self.drawing_mode = not self.drawing_mode
                print(f"Drawing mode: {self.drawing_mode}")
            elif len(key) == 1 and key.isprintable() and not self._is_ctrl_pressed():
                self._insert_character(key)
            # Ignore modifier keys and everything else

            self._render()

    def _handle_keyup(self, key: str) -> None:
        if key == "LeftControl" or key == "RightControl" or key == "Control_L" or key == "Control_R":
            self.ctrl_pressed = False

    def _is_ctrl_pressed(self) -> bool:
        return self.ctrl_pressed

    def _handle_mousedown(self, payload: str) -> None:
        if not self.drawing_mode:
            return
        
        x_str, _, y_str = payload.partition(",")
        try:
            x, y = int(x_str), int(y_str)
            self.drag_start = (x, y)
            print(f"CLIENT: drawing started at ({x}, {y})")
        except ValueError:
            pass

    def _handle_mouseup(self, payload: str) -> None:
        if not self.drawing_mode or not self.drag_start:
            return
        
        x_str, _, y_str = payload.partition(",")
        try:
            x, y = int(x_str), int(y_str)
            start_x, start_y = self.drag_start
            
            # Calculate rectangle dimensions
            width = abs(x - start_x)
            height = abs(y - start_y)
            
            # Calculate top-left corner
            rect_x = min(start_x, x)
            rect_y = min(start_y, y)
            
            # Draw the rectangle
            self._send_command(f"rect,{rect_x},{rect_y},{width},{height},#ff0000")
            print(f"CLIENT: drew rectangle at ({rect_x}, {rect_y}) size {width}x{height}")
            
            self.drag_start = None
        except ValueError:
            pass

    def _handle_mousemove(self, payload: str) -> None:
        # Could add preview drawing here in the future
        pass

    def _handle_resize(self, payload: str) -> None:
        width_str, _, height_str = payload.partition(",")
        try:
            width = int(width_str)
            height = int(height_str)
        except ValueError:
            return

        with self.lock:
            if width > 0:
                self.canvas_width = width
            if height > 0:
                self.canvas_height = height
            self._render()

    def _insert_character(self, char: str) -> None:
        line = self.buffer[self.cursor_row]
        self.buffer[self.cursor_row] = (
            line[: self.cursor_col] + char + line[self.cursor_col :]
        )
        self.cursor_col += 1

    def _insert_newline(self) -> None:
        line = self.buffer[self.cursor_row]
        before = line[: self.cursor_col]
        after = line[self.cursor_col :]
        self.buffer[self.cursor_row] = before
        self.buffer.insert(self.cursor_row + 1, after)
        self.cursor_row += 1
        self.cursor_col = 0

    def _backspace(self) -> None:
        if self.cursor_col > 0:
            line = self.buffer[self.cursor_row]
            self.buffer[self.cursor_row] = (
                line[: self.cursor_col - 1] + line[self.cursor_col :]
            )
            self.cursor_col -= 1
            return

        if self.cursor_row == 0:
            return

        current_line = self.buffer.pop(self.cursor_row)
        self.cursor_row -= 1
        self.cursor_col = len(self.buffer[self.cursor_row])
        self.buffer[self.cursor_row] += current_line

    def _move_left(self) -> None:
        if self.cursor_col > 0:
            self.cursor_col -= 1
        elif self.cursor_row > 0:
            self.cursor_row -= 1
            self.cursor_col = len(self.buffer[self.cursor_row])

    def _move_right(self) -> None:
        line_length = len(self.buffer[self.cursor_row])
        if self.cursor_col < line_length:
            self.cursor_col += 1
        elif self.cursor_row < len(self.buffer) - 1:
            self.cursor_row += 1
            self.cursor_col = 0

    def _move_up(self) -> None:
        if self.cursor_row == 0:
            return
        self.cursor_row -= 1
        self.cursor_col = min(self.cursor_col, len(self.buffer[self.cursor_row]))

    def _move_down(self) -> None:
        if self.cursor_row >= len(self.buffer) - 1:
            return
        self.cursor_row += 1
        self.cursor_col = min(self.cursor_col, len(self.buffer[self.cursor_row]))

    def _render(self) -> None:
            for idx, line in enumerate(self.buffer):
                if line:
                    y = idx * LINE_HEIGHT
                    self._send_command(
                        f"text,0,{y},{FONT_COLOR},{line}"
                    )

            if not any(self.buffer):
                self._send_command(
                    f"text,0,0,{HINT_COLOR},{HINT_TEXT}"
                )

            cursor_x = self.cursor_col * CHAR_WIDTH
            cursor_y = self.cursor_row * LINE_HEIGHT
            self._send_command(
                f"rect,{cursor_x},{cursor_y},{CURSOR_WIDTH},{LINE_HEIGHT},{CURSOR_COLOR}"
            )

    def _send_command(self, command: str) -> None:
        try:
            self.sock.sendall((command + "\n").encode())
        except OSError:
            self.stop()


def main() -> None:
    client = TextEditorClient()
    client.connect()


if __name__ == "__main__":
    main()


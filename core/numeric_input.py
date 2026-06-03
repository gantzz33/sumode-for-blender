# su_modeling_mode/core/numeric_input.py
# -*- coding: utf-8 -*-

try:
    from ..preferences import parse_length_value
except Exception:
    parse_length_value = None


class NumericInput:
    def __init__(self):
        self.buffer = ""
        self.is_active = False

    def handle_event(self, event):
        if event.value != 'PRESS':
            return False

        key_map = {
            'ZERO': '0', 'ONE': '1', 'TWO': '2', 'THREE': '3', 'FOUR': '4',
            'FIVE': '5', 'SIX': '6', 'SEVEN': '7', 'EIGHT': '8', 'NINE': '9',
            'NUMPAD_0': '0', 'NUMPAD_1': '1', 'NUMPAD_2': '2', 'NUMPAD_3': '3',
            'NUMPAD_4': '4', 'NUMPAD_5': '5', 'NUMPAD_6': '6', 'NUMPAD_7': '7',
            'NUMPAD_8': '8', 'NUMPAD_9': '9',
            'PERIOD': '.', 'NUMPAD_PERIOD': '.',
            'MINUS': '-', 'NUMPAD_MINUS': '-',
            'COMMA': ',',
            # Unit suffix support for direct typed inputs.
            'M': 'm', 'C': 'c'
        }

        if event.type in key_map:
            self.buffer += key_map[event.type]
            self.is_active = True
            return True

        if event.type == 'BACK_SPACE' and self.buffer:
            self.buffer = self.buffer[:-1]
            return True

        if event.type in {'RET', 'NUMPAD_ENTER'}:
            if self.is_active:
                return True

        return False

    def parse_length(self, context=None):
        if not self.buffer:
            return None
        if parse_length_value is not None:
            return parse_length_value(self.buffer, context=context)
        try:
            return float(self.buffer) / 1000.0
        except Exception:
            return None

    def parse_2d_input(self, context=None):
        if not self.buffer:
            return None
        parts = self.buffer.split(',')
        try:
            if len(parts) == 1:
                val = parse_length_value(parts[0], context=context) if parse_length_value else float(parts[0]) / 1000.0
                if val is None:
                    return None
                return (val, val)
            elif len(parts) >= 2:
                x = parse_length_value(parts[0], context=context) if parse_length_value else float(parts[0]) / 1000.0
                y = parse_length_value(parts[1], context=context) if parse_length_value else float(parts[1]) / 1000.0
                if x is None or y is None:
                    return None
                return (x, y)
        except Exception:
            return None
        return None

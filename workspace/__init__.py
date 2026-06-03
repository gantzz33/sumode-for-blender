# -*- coding: utf-8 -*-
from .create_workspace import switch_to_su_workspace, create_su_workspace, get_workspace


def register():
    from . import create_workspace, su_keymap
    create_workspace.register()
    su_keymap.register()


def unregister():
    from . import su_keymap, create_workspace
    su_keymap.unregister()
    create_workspace.unregister()

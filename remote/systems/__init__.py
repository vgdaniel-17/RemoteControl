import sys

# each system has its own file with the same functions
match sys.platform:
    case "win32":
        from remote.systems import windows as system
    case "darwin":
        from remote.systems import mac as system
    case _:
        from remote.systems import linux as system

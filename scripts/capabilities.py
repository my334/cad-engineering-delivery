"""Discover installed dependencies; not proof of a successful native CAD session."""
import json, platform, shutil, importlib.util

def probe():
    commands={k:shutil.which(k) for k in ('accoreconsole','ODAFileConverter','dwgwrite','dwgread','dwg2dxf','dxf2dwg','openscad','FreeCADCmd','solidcraft-cli')}
    modules={k:importlib.util.find_spec(k) is not None for k in ('ezdxf','win32com','cadquery','omnicad')}
    return {'platform':platform.system(),'commands':commands,'modules':modules,'dwg_status':'NOT_TESTED' if any(commands[k] for k in ('accoreconsole','ODAFileConverter','dwgwrite','dxf2dwg')) or modules['win32com'] else 'BLOCKED','note':'Installed dependency alone does not prove generation or readback.'}
if __name__=='__main__':print(json.dumps(probe(),indent=2))

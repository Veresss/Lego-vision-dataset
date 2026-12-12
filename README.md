Blender code:

``` python
import bpy

filepath = r"to\python\file"

text = bpy.data.texts.load(filepath)

with open(filepath, "r", encoding="utf-8") as f:
  text.clear()
  text.write(f.read())

exec(compile(text.as_string(), filepath, "exec"), {"__name__": "__main__"})
```
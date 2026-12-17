def heightfield_job(image_rel: str, tools_block: str) -> str:
    return f"""Sheet:
  width: 200mm
  height: 200mm
  thickness: 19mm
  material: mdf

children:
- Rect:
    id: relief
    at:
      x: 100mm
      y: 100mm
      width: 120mm
      height: 120mm
    children:
      - Heightfield:
          image: {image_rel}
          size:
            width: 100mm
            height: 100mm
          depth: 4mm
{tools_block}
"""

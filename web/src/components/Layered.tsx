import type { ImageRow } from '../api/client'

export function Layered({ row, overlay, alt }: { row: ImageRow; overlay: boolean; alt: string }) {
  return (
    <div className="layered">
      <img src={row.image_png} alt={alt} />
      {overlay && <img src={row.overlay_png} alt="" aria-hidden="true" />}
    </div>
  )
}

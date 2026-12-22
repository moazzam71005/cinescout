import type { ImageRow } from '../api/client'

/** One scout image with an optional layer on top, cropped to the heart when a box is given (normalised x0,y0,x1,y1). */
export function Viewer({ row, box, layer, alt }: { row: ImageRow; box: number[] | null; layer: string | null; alt: string }) {
  const style = box
    ? { width: `${100 / (box[2] - box[0])}%`, transform: `translate(${-box[0] * 100}%, ${-box[1] * 100}%)` }
    : undefined
  return (
    <div className={`viewer${box ? ' zoomed' : ''}`}>
      <div className="layered" style={style}>
        <img src={row.image_png} alt={alt} />
        {layer && <img src={layer} alt="" aria-hidden="true" />}
      </div>
    </div>
  )
}

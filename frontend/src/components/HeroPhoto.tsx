import { FOOT_BLUR, HERO_REACH, fade, heroFoot } from './heroSize'

/**
 * An artist's picture from side to side of the page, as the iPhone app has it: its foot fades
 * through a blur into a mirrored, blurred copy that carries on behind the page and fades out,
 * so there's no line where the picture ends.
 */
export function HeroPhoto({
  src,
  height,
  position,
  shown,
  moving,
  onLoad,
  onError,
}: {
  src: string
  height: number
  /** Which part shows, as `object-position` has it. */
  position: string
  shown: boolean
  /** Its size was just changed: it glides to the new one. */
  moving: boolean
  onLoad: (natural: { w: number; h: number }) => void
  onError: () => void
}) {
  const glide = moving ? 'transition-[height] duration-350 ease-[cubic-bezier(0.2,0.8,0.2,1)] motion-reduce:transition-none' : ''
  const picture = `block w-full max-w-none object-cover ${glide}`
  const placed = { height, objectPosition: position }
  return (
    <div className={`transition-opacity duration-700 ${shown ? 'opacity-100' : 'opacity-0'}`}>
      <div className="absolute inset-0 opacity-40" style={fade(`calc(100% - ${HERO_REACH}px)`, '100%', true)}>
        {/* (Blurred as one, so there's no line where the two meet; wider than the page, so its
            sides don't fade.) */}
        <div className="absolute -inset-x-[6%] top-0" style={{ filter: 'blur(50px) saturate(125%)' }}>
          <img src={src} alt="" className={picture} style={placed} />
          <img src={src} alt="" className={`${picture} -scale-y-100`} style={placed} />
        </div>
      </div>
      <div className={`absolute inset-x-0 top-0 overflow-hidden ${glide}`} style={{ height, ...heroFoot }}>
        <img
          src={src}
          alt=""
          className={picture}
          style={placed}
          onLoad={(e) => {
            const { naturalWidth: w, naturalHeight: h } = e.currentTarget
            onLoad({ w, h })
          }}
          onError={onError}
        />
        <div className="absolute inset-0" style={fade(`${FOOT_BLUR * 100}%`, '100%', false)}>
          <img src={src} alt="" className={`${picture} blur-[16px]`} style={placed} />
        </div>
      </div>
    </div>
  )
}

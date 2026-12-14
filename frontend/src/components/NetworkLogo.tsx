import networkLogoDark from '../assets/network/humpback-network-oneline-dark.svg?url'
import networkLogoLight from '../assets/network/humpback-network-oneline-light.svg?url'
import { Tooltip } from './Tooltip'

/** The network's own logo (three whales nose to tail), as its brand licence has it:
 * unchanged. At the top of each humpback.network page (and beside Get started's network
 * step: `className` places it), and a link to the network's site. */
export function NetworkLogo({ className = 'grid w-full place-items-center' }: { className?: string }) {
  return (
    <div className={className}>
      <Tooltip content="Humpback servers working together. There’s no central service, and everything one server asks of another is signed.">
        <a href="https://humpback.network" target="_blank" rel="noreferrer" data-no-out aria-label="Humpback network (humpback.network)">
          <img src={networkLogoDark} alt="" className="logo-on-dark h-16 w-auto" />
          <img src={networkLogoLight} alt="" className="logo-on-light h-16 w-auto" />
        </a>
      </Tooltip>
    </div>
  )
}

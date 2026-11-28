// The note at the top of the dashboard and Session replay after an upgrade from a version before 0.6.2, which counted
// each tab as a session of its own, while AgentCake joins those tabs into sessions across tabs (the API's
// visit_upgrade, in /api/overview and /api/sessions; SERVER.md). As PostHog does while it catches up, the numbers show
// as they are, with this note above them, and it goes once every tab is joined (visit_upgrade null).
import { Combine, DatabaseBackup, HardDrive } from "lucide-react"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { DocumentLink } from "@/components/cake/bits"
import type { VisitUpgrade } from "@/data/types"
import { bytes, integer } from "@/lib/format"
import { PRODUCT_NAME } from "@/lib/product"
import { WORDS } from "@/lib/words"

/** Joining: an Alert info with how many of the tabs are joined, of those there were when it began (total_tabs).
 *  Waiting to begin, because the backup it makes first found too little free disk ("space", with the bytes the backup
 *  needs) or couldn't be made ("backup": its log says why), each tried again every 30 seconds: an Alert warn that
 *  says what to do. */
export function VisitUpgradeNote({ upgrade }: { upgrade: VisitUpgrade | null }) {
  if (!upgrade) return null
  const words = WORDS.visitUpgrade
  if (!upgrade.waiting) {
    return (
      <Alert variant="info"><Combine aria-hidden /><AlertTitle>{words.joiningTitle}</AlertTitle>
        <AlertDescription>{words.joining(integer(upgrade.total_tabs - upgrade.pending_tabs), integer(upgrade.total_tabs), PRODUCT_NAME)}</AlertDescription></Alert>
    )
  }
  const space = upgrade.waiting === "space"
  const Icon = space ? HardDrive : DatabaseBackup
  const needed = upgrade.needed_bytes === null ? null : bytes(upgrade.needed_bytes)
  return (
    <Alert variant="warn"><Icon aria-hidden /><AlertTitle>{words.waitingTitle}</AlertTitle>
      <AlertDescription><>{space ? words.space(needed, PRODUCT_NAME) : words.backup(PRODUCT_NAME)} <DocumentLink path="SERVER.md" />.</></AlertDescription></Alert>
  )
}

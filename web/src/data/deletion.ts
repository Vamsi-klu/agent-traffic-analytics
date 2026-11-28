// What a page shows after POST /api/delete (agentcake/api/deletion.py): the replay page's Delete session and the
// settings page's Delete all data read its answer and its failures the same way.
import { asApiError } from "./api"
import type { DeleteCleanup, SessionDeletion } from "./session-types"

const SERVER_FAILURE = 500 // protocol: HTTP 5xx is the server's own failure, whose words are a database's or a file system's

const left = (outcome: DeleteCleanup | undefined) => Boolean(outcome?.error || outcome?.log_cleared === false)

/** Whether the database's rewrite, a backup or cake.log still holds traces of what was deleted: running the deletion
 *  again finishes it. An answer without these fields has nothing left. */
export function cleanupLeft(result: SessionDeletion): boolean {
  return left(result.database) || Boolean(result.backups?.some(left)) || Boolean(result.log_error)
}

/** A failed deletion in a sentence for the page: the server's own sentence when it explains a refusal (4xx), the
 *  browser's when the server can't be reached, and `retry` for the server's failures, whose text isn't for a page. */
export function deletionFailure(error: unknown, retry: string): string {
  const failed = asApiError(error)
  return failed.status >= SERVER_FAILURE ? retry : failed.message
}

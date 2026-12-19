import { useAuth } from '../store/auth'
import { deskPath } from '../lib/paths'

/** Build a desk URL for the signed-in user, e.g. useDeskPath('/settings'). */
export default function useDeskPath() {
  const user = useAuth(s => s.user)
  return (suffix = '') => deskPath(user, suffix)
}

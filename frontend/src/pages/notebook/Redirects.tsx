import { Navigate, useParams } from 'react-router-dom'
import { useProjects } from './EntryList'

/** Old addresses of the notebook (bookmarks, links in old pages). */
export function OldProject() {
  const id = Number(useParams().projectId)
  const projects = useProjects()
  if (projects.isPending) return null
  const p = projects.data?.find((x) => x.id === id)
  return <Navigate replace to={p ? `/notebook/entries/${p.page_id}` : '/notebook'} />
}
export function OldEdit() {
  return <Navigate replace to={`/notebook/entries/${useParams().entryId}`} />
}

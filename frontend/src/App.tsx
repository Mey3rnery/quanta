import { Center, Loader } from '@mantine/core'
import { useQuery } from '@tanstack/react-query'
import { Navigate, Route, Routes } from 'react-router-dom'
import { api } from './api'
import { AuthProvider, useAuth, useMe } from './auth'
import Layout from './components/Layout'
import Home from './pages/Home'
import Login from './pages/Login'
import Profile from './pages/Profile'
import Setup from './pages/Setup'
import Soon from './pages/Soon'
import Users from './pages/admin/Users'
import EntryEditor from './pages/notebook/EntryEditor'
import EntryPage from './pages/notebook/EntryPage'
import NotebookHome from './pages/notebook/NotebookHome'
import ProjectPage from './pages/notebook/ProjectPage'

function FullPageLoader() {
  return (
    <Center h="100vh">
      <Loader />
    </Center>
  )
}

export default function App() {
  const me = useMe()
  const status = useQuery({
    queryKey: ['auth-status'],
    queryFn: () => api<{ needs_setup: boolean }>('/auth/status'),
    enabled: me.data === null,
  })

  if (me.isPending) return <FullPageLoader />
  if (!me.data) {
    if (status.isPending) return <FullPageLoader />
    return status.data?.needs_setup ? <Setup /> : <Login />
  }
  return (
    <AuthProvider user={me.data}>
      <AuthedRoutes />
    </AuthProvider>
  )
}

function AuthedRoutes() {
  const { can } = useAuth()
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="notebook" element={<NotebookHome />} />
        <Route path="notebook/projects/:projectId" element={<ProjectPage />} />
        <Route path="notebook/projects/:projectId/new" element={<EntryEditor />} />
        <Route path="notebook/entries/:entryId" element={<EntryPage />} />
        <Route path="notebook/entries/:entryId/rev/:rev" element={<EntryPage />} />
        <Route path="notebook/entries/:entryId/edit" element={<EntryEditor />} />
        <Route path="profile" element={<Profile />} />
        {can('admin') && <Route path="admin/users" element={<Users />} />}
        <Route path="soon/:module" element={<Soon />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}

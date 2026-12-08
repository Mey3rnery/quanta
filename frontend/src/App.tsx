import { Center, Loader } from '@mantine/core'
import { DatesProvider } from '@mantine/dates'
import { useTranslation } from 'react-i18next'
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
import Network from './pages/admin/Network'
import Backups from './pages/admin/Backups'
import Chat from './pages/chat/Chat'
import PdfAnnotator from './pages/chat/PdfAnnotator'
import Inventory, { ByCode, ItemForm, ItemPage } from './pages/inventory/Inventory'
import Orders from './pages/inventory/Orders'
import CostsPage from './pages/inventory/Costs'
import Gases, { GasPage } from './pages/gases/Gases'
import Compute, { ResourcePage } from './pages/compute/Compute'
import Seminars, { SeminarPage } from './pages/seminars/Seminars'
import DataList, { Compare, DatasetPage } from './pages/data/Data'
import Tools from './pages/tools/Tools'
import Mail from './pages/mail/Mail'
import MyCalendar from './pages/calendar/MyCalendar'
import Users from './pages/admin/Users'
import { RemoteBookingPage } from './pages/bookings/RemoteBookings'
import PartnerEquipmentPage from './pages/partners/PartnerEquipmentPage'
import MaintenanceOverview from './pages/maintenance/MaintenanceOverview'
import TicketPage from './pages/maintenance/TicketPage'
import BookingPage from './pages/bookings/BookingPage'
import Bookings from './pages/bookings/Bookings'
import EquipmentForm from './pages/equipment/EquipmentForm'
import EquipmentList from './pages/equipment/EquipmentList'
import EquipmentPage from './pages/equipment/EquipmentPage'
import LabPage from './pages/labs/LabPage'
import Labs from './pages/labs/Labs'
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
      <LocalizedDates>
        <AuthedRoutes />
      </LocalizedDates>
    </AuthProvider>
  )
}

function LocalizedDates({ children }: { children: React.ReactNode }) {
  const { i18n } = useTranslation()
  return (
    <DatesProvider settings={{ locale: i18n.language === 'pt-BR' ? 'pt-br' : 'en', firstDayOfWeek: 1 }}>
      {children}
    </DatesProvider>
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
        <Route path="chat" element={<Chat />} />
        <Route path="chat/:conversationId" element={<Chat />} />
        <Route path="chat/files/:attachmentId/pdf" element={<PdfAnnotator />} />
        <Route path="mail" element={<Mail />} />
        <Route path="calendar" element={<MyCalendar />} />
        <Route path="labs" element={<Labs />} />
        <Route path="labs/:labId" element={<LabPage />} />
        <Route path="equipment" element={<EquipmentList />} />
        <Route path="equipment/new" element={<EquipmentForm />} />
        <Route path="equipment/:equipmentId" element={<EquipmentPage />} />
        <Route path="equipment/:equipmentId/edit" element={<EquipmentForm />} />
        <Route path="bookings" element={<Bookings />} />
        <Route path="bookings/:bookingId" element={<BookingPage />} />
        <Route path="bookings/remote/:bookingId" element={<RemoteBookingPage />} />
        <Route path="partners/:peerId/equipment/:equipmentId" element={<PartnerEquipmentPage />} />
        <Route path="maintenance" element={<MaintenanceOverview />} />
        <Route path="tools" element={<Tools />} />
        <Route path="tools/:tool" element={<Tools />} />
        <Route path="data" element={<DataList />} />
        <Route path="data/compare" element={<Compare />} />
        <Route path="data/:datasetId" element={<DatasetPage />} />
        <Route path="seminars" element={<Seminars />} />
        <Route path="seminars/:seminarId" element={<SeminarPage />} />
        <Route path="compute" element={<Compute />} />
        <Route path="compute/:resourceId" element={<ResourcePage />} />
        <Route path="gases" element={<Gases />} />
        <Route path="gases/:containerId" element={<GasPage />} />
        <Route path="inventory" element={<Inventory />} />
        <Route path="inventory/new" element={<ItemForm />} />
        <Route path="inventory/orders" element={<Orders />} />
        <Route path="inventory/costs" element={<CostsPage />} />
        <Route path="inventory/code/:code" element={<ByCode />} />
        <Route path="inventory/:itemId" element={<ItemPage />} />
        <Route path="inventory/:itemId/edit" element={<ItemForm key="edit" />} />
        <Route path="maintenance/tickets/:ticketId" element={<TicketPage />} />
        <Route path="profile" element={<Profile />} />
        {can('admin') && <Route path="admin/users" element={<Users />} />}
        {can('admin') && <Route path="admin/network" element={<Network />} />}
        {can('admin') && <Route path="admin/backups" element={<Backups />} />}
        <Route path="soon/:module" element={<Soon />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}

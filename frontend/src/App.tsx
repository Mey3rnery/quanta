import { Center, Loader } from '@mantine/core'
import { DatesProvider } from '@mantine/dates'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api'
import { AuthProvider, useAuth, useMe } from './auth'
import Layout from './components/Layout'
import Home from './pages/Home'
import Login from './pages/Login'
import Profile from './pages/Profile'
import Setup from './pages/Setup'
import Projects from './pages/research/Projects'
import ProjectPage from './pages/research/ProjectPage'
import Tasks from './pages/research/Tasks'
import Advising from './pages/research/Advising'
import Trainings from './pages/team/Trainings'
import Arrivals from './pages/team/Arrivals'
import Notices from './pages/team/Notices'
import Loans from './pages/team/Loans'
import Safety from './pages/team/Safety'
import Funds from './pages/team/Funds'
import Network from './pages/admin/Network'
import Backups from './pages/admin/Backups'
import Devices from './pages/hub/Devices'
import Join from './pages/hub/Join'
import Chat from './pages/chat/Chat'
import PdfAnnotator from './pages/chat/PdfAnnotator'
import Inventory, { ByCode, ItemForm, ItemPage } from './pages/inventory/Inventory'
import Orders from './pages/inventory/Orders'
import WastePage from './pages/inventory/Waste'
import CostsPage from './pages/inventory/Costs'
import Gases, { GasPage } from './pages/gases/Gases'
import Compute, { ResourcePage } from './pages/compute/Compute'
import Seminars, { SeminarPage } from './pages/seminars/Seminars'
import WatchPage from './pages/data/Watch'
import Budgets from './pages/budgets/Budgets'
import BudgetPage from './pages/budgets/BudgetPage'
import Suppliers from './pages/budgets/Suppliers'
import Instruments from './pages/instruments/Instruments'
import MeasurePage from './pages/instruments/MeasurePage'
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
import ComparePage from './pages/notebook/ComparePage'
import EntryPage from './pages/notebook/EntryPage'
import NotebookHome from './pages/notebook/NotebookHome'
import { OldEdit, OldProject } from './pages/notebook/Redirects'
import TrashPage from './pages/notebook/TrashPage'
import NotebookShell from './pages/notebook/NotebookShell'

function FullPageLoader() {
  return (
    <Center h="100vh">
      <Loader />
    </Center>
  )
}

export default function App() {
  const me = useMe(), joining = useLocation().pathname === '/join'
  const status = useQuery({
    queryKey: ['auth-status'],
    queryFn: () => api<{ needs_setup: boolean }>('/auth/status'),
    enabled: me.data === null,
  })

  if (joining) return <Join />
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
      <Route element={<NotebookShell />}>
        <Route path="notebook" element={<NotebookHome />} />
        <Route path="notebook/trash" element={<TrashPage />} />
        <Route path="notebook/entries/:entryId" element={<EntryPage />} />
        <Route path="notebook/entries/:entryId/rev/:rev" element={<EntryPage />} />
        <Route path="notebook/entries/:entryId/compare/:old/:rev" element={<ComparePage />} />
        <Route path="notebook/entries/:entryId/edit" element={<OldEdit />} />
        <Route path="notebook/projects/:projectId" element={<OldProject />} />
      </Route>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="chat" element={<Chat />} />
        <Route path="chat/:conversationId" element={<Chat />} />
        <Route path="chat/files/:attachmentId/pdf" element={<PdfAnnotator />} />
        <Route path="mail" element={<Mail />} />
        <Route path="calendar" element={<MyCalendar />} />
        <Route path="devices" element={<Devices />} />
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
        <Route path="budgets" element={<Budgets />} />
        <Route path="suppliers" element={<Suppliers />} />
        <Route path="budgets/:id" element={<BudgetPage />} />
        <Route path="instruments" element={<Instruments />} />
        <Route path="measures/:id" element={<MeasurePage />} />
        <Route path="data/folders" element={<WatchPage />} />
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
        <Route path="inventory/waste" element={<WastePage />} />
        <Route path="inventory/costs" element={<CostsPage />} />
        <Route path="inventory/code/:code" element={<ByCode />} />
        <Route path="inventory/:itemId" element={<ItemPage />} />
        <Route path="inventory/:itemId/edit" element={<ItemForm key="edit" />} />
        <Route path="maintenance/tickets/:ticketId" element={<TicketPage />} />
        <Route path="profile" element={<Profile />} />
        {can('admin') && <Route path="admin/users" element={<Users />} />}
        {can('admin') && <Route path="admin/network" element={<Network />} />}
        {can('admin') && <Route path="admin/backups" element={<Backups />} />}
        <Route path="projects" element={<Projects />} />
        <Route path="projects/:projectId" element={<ProjectPage />} />
        <Route path="tasks" element={<Tasks />} />
        <Route path="advising" element={<Advising />} />
        <Route path="trainings" element={<Trainings />} />
        <Route path="arrivals" element={<Arrivals />} />
        <Route path="board" element={<Notices />} />
        <Route path="loans" element={<Loans />} />
        <Route path="safety" element={<Safety />} />
        <Route path="funds" element={<Funds />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  )
}

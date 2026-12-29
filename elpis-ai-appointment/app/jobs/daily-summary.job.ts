import type { JobDefinition } from '@fsiaonma/elpis';
import { AppointmentRepository } from '../modules/store/appointment-data';

const dailySummaryJob: JobDefinition = {
  name: 'daily-summary',
  async run({ input }) {
    const params = (input || {}) as { projKey?: string };
    const clinicStats = AppointmentRepository.getStats('clinic');
    const salonStats = AppointmentRepository.getStats('salon');
    return {
      generatedAt: new Date().toISOString(),
      requestedProj: params.projKey || 'all',
      summaries: {
        clinic: {
          totalBookings: clinicStats.totalBookings,
          pendingCount: clinicStats.pendingCount,
          totalRevenue: clinicStats.totalRevenue,
        },
        salon: {
          totalBookings: salonStats.totalBookings,
          pendingCount: salonStats.pendingCount,
          totalRevenue: salonStats.totalRevenue,
        },
      },
    };
  },
};

export default dailySummaryJob;


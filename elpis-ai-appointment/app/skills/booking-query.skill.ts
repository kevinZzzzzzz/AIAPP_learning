import type { SkillDefinition } from '@fsiaonma/elpis';
import { AppointmentRepository } from '../modules/store/appointment-data';

const bookingQuerySkill: SkillDefinition = {
  name: 'booking-query',
  description: '查询指定项目(clinic 或 salon)下的预约工单列表与排期统计摘要',
  inputSchema: {
    type: 'object',
    properties: {
      projKey: {
        type: 'string',
        description: '项目标识，如 clinic（医疗门诊）或 salon（美业沙龙）',
      },
      status: {
        type: 'string',
        description: '可选状态过滤：待确认 / 已确认 / 已完成 / 已取消',
      },
      customer_name: {
        type: 'string',
        description: '可选客户姓名模糊搜索',
      },
    },
    required: ['projKey'],
  },
  async execute(input: unknown) {
    const params = (input || {}) as {
      projKey?: string;
      status?: string;
      customer_name?: string;
    };
    const projKey = params.projKey || 'clinic';
    const { list, total } = AppointmentRepository.listBookings(projKey, {
      status: params.status,
      customer_name: params.customer_name,
      page: 1,
      size: 20,
    });
    const stats = AppointmentRepository.getStats(projKey);
    return {
      projKey,
      matchedTotal: total,
      bookings: list,
      overview: {
        totalBookings: stats.totalBookings,
        pendingCount: stats.pendingCount,
        confirmedCount: stats.confirmedCount,
        totalRevenue: stats.totalRevenue,
      },
    };
  },
};

export default bookingQuerySkill;


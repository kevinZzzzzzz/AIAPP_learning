import type { SkillDefinition } from '@fsiaonma/elpis';
import { AppointmentRepository } from '../modules/store/appointment-data';

const bookingCreateSkill: SkillDefinition = {
  name: 'booking-create',
  description: '为客户创建一笔新的预约工单（适用于门诊挂号或美业沙龙排期）',
  inputSchema: {
    type: 'object',
    properties: {
      projKey: {
        type: 'string',
        description: '项目标识：clinic 或 salon',
      },
      customer_name: {
        type: 'string',
        description: '客户/就诊人姓名',
      },
      customer_phone: {
        type: 'string',
        description: '联系电话',
      },
      service_name: {
        type: 'string',
        description: '预约的服务/科室名称',
      },
      appointment_time: {
        type: 'string',
        description: '预约时间段，如 2026-12-30 09:30',
      },
      remark: {
        type: 'string',
        description: '备注要求',
      },
    },
    required: ['projKey', 'customer_name', 'customer_phone', 'service_name', 'appointment_time'],
  },
  async execute(input: unknown) {
    const payload = input as {
      projKey: string;
      customer_name: string;
      customer_phone: string;
      service_name: string;
      appointment_time: string;
      remark?: string;
    };
    const created = AppointmentRepository.createBooking(payload.projKey || 'clinic', {
      customer_name: payload.customer_name,
      customer_phone: payload.customer_phone,
      service_name: payload.service_name,
      appointment_time: payload.appointment_time,
      remark: payload.remark || '由 AI Agent 创建',
      status: '待确认',
    });
    return created;
  },
};

export default bookingCreateSkill;


export interface BookingRecord {
  booking_id: string;
  proj_key: string;
  customer_name: string;
  customer_phone: string;
  service_name: string;
  appointment_time: string;
  fee: number;
  status: string;
  remark: string;
  create_time: string;
}

export interface ServiceItemRecord {
  service_id: string;
  proj_key: string;
  service_name: string;
  provider_name: string;
  duration_min: number;
  price: number;
  quota: number;
}

function nowText(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

const servicesStore: Record<string, ServiceItemRecord[]> = {
  clinic: [
    {
      service_id: 'SRV-C101',
      proj_key: 'clinic',
      service_name: '口腔正畸专家门诊',
      provider_name: '周明远 主任医师',
      duration_min: 30,
      price: 80,
      quota: 25,
    },
    {
      service_id: 'SRV-C102',
      proj_key: 'clinic',
      service_name: '心血管内科特需门诊',
      provider_name: '林静姝 主任医师',
      duration_min: 40,
      price: 150,
      quota: 15,
    },
    {
      service_id: 'SRV-C103',
      proj_key: 'clinic',
      service_name: '中医针灸理疗专科',
      provider_name: '陈国栋 副主任医师',
      duration_min: 45,
      price: 120,
      quota: 30,
    },
    {
      service_id: 'SRV-C104',
      proj_key: 'clinic',
      service_name: '眼科视光与干眼诊疗',
      provider_name: '赵清禾 主治医师',
      duration_min: 25,
      price: 60,
      quota: 40,
    },
  ],
  salon: [
    {
      service_id: 'SRV-S201',
      proj_key: 'salon',
      service_name: '法式精油深层舒缓 SPA',
      provider_name: 'Vivian 首席芳疗师',
      duration_min: 90,
      price: 680,
      quota: 8,
    },
    {
      service_id: 'SRV-S202',
      proj_key: 'salon',
      service_name: '黑金鱼子酱抗衰面部护理',
      provider_name: 'Elena 护肤主理人',
      duration_min: 75,
      price: 980,
      quota: 6,
    },
    {
      service_id: 'SRV-S203',
      proj_key: 'salon',
      service_name: '日式碳酸头皮水疗养护',
      provider_name: 'Kiki 养发总监',
      duration_min: 60,
      price: 420,
      quota: 12,
    },
    {
      service_id: 'SRV-S204',
      proj_key: 'salon',
      service_name: '高定纯欲风艺术美甲建构',
      provider_name: 'Momo 艺术美甲师',
      duration_min: 90,
      price: 360,
      quota: 10,
    },
  ],
};

const bookingsStore: Record<string, BookingRecord[]> = {
  clinic: [
    {
      booking_id: 'BK-20261229-001',
      proj_key: 'clinic',
      customer_name: '张景轩',
      customer_phone: '13810248801',
      service_name: '口腔正畸专家门诊',
      appointment_time: '2026-12-30 09:30',
      fee: 80,
      status: '已确认',
      remark: '隐形牙套复诊第 4 期调整',
      create_time: '2026-12-29 09:15:20',
    },
    {
      booking_id: 'BK-20261229-002',
      proj_key: 'clinic',
      customer_name: '李婉清',
      customer_phone: '13920487712',
      service_name: '心血管内科特需门诊',
      appointment_time: '2026-12-30 10:30',
      fee: 150,
      status: '待确认',
      remark: '近期偶发心悸，携带动态心电图报告复查',
      create_time: '2026-12-29 10:02:11',
    },
    {
      booking_id: 'BK-20261229-003',
      proj_key: 'clinic',
      customer_name: '王泽宇',
      customer_phone: '13766554433',
      service_name: '中医针灸理疗专科',
      appointment_time: '2026-12-29 15:00',
      fee: 120,
      status: '已完成',
      remark: '长期伏案颈肩酸痛理疗',
      create_time: '2026-12-28 16:40:00',
    },
    {
      booking_id: 'BK-20261229-004',
      proj_key: 'clinic',
      customer_name: '沈佳宜',
      customer_phone: '13699881122',
      service_name: '眼科视光与干眼诊疗',
      appointment_time: '2026-12-31 14:00',
      fee: 60,
      status: '待确认',
      remark: '干眼雾化熏蒸体验与视力复查',
      create_time: '2026-12-29 11:25:45',
    },
  ],
  salon: [
    {
      booking_id: 'BK-20261229-101',
      proj_key: 'salon',
      customer_name: '苏明玉',
      customer_phone: '13588009911',
      service_name: '黑金鱼子酱抗衰面部护理',
      appointment_time: '2026-12-30 14:00',
      fee: 980,
      status: '已确认',
      remark: '预留静谧独立 VIP 星空包间，洋甘菊香薰',
      create_time: '2026-12-29 09:50:12',
    },
    {
      booking_id: 'BK-20261229-102',
      proj_key: 'salon',
      customer_name: '顾佳怡',
      customer_phone: '13866778899',
      service_name: '法式精油深层舒缓 SPA',
      appointment_time: '2026-12-30 16:30',
      fee: 680,
      status: '待确认',
      remark: '肩颈力度适中，搭配甜橙精油',
      create_time: '2026-12-29 10:35:00',
    },
    {
      booking_id: 'BK-20261229-103',
      proj_key: 'salon',
      customer_name: '唐晶晶',
      customer_phone: '13900112233',
      service_name: '日式碳酸头皮水疗养护',
      appointment_time: '2026-12-29 13:00',
      fee: 420,
      status: '已完成',
      remark: '黑卡年度会员权益核销',
      create_time: '2026-12-28 18:10:30',
    },
  ],
};

export const AppointmentRepository = {
  getBookingsBucket(projKey = 'clinic'): BookingRecord[] {
    if (!bookingsStore[projKey]) {
      bookingsStore[projKey] = [];
    }
    return bookingsStore[projKey];
  },

  getServicesBucket(projKey = 'clinic'): ServiceItemRecord[] {
    if (!servicesStore[projKey]) {
      servicesStore[projKey] = [];
    }
    return servicesStore[projKey];
  },

  listBookings(
    projKey: string,
    query: {
      page?: number | string;
      size?: number | string;
      customer_name?: string;
      customer_phone?: string;
      service_name?: string;
      status?: string;
    },
  ) {
    const bucket = this.getBookingsBucket(projKey);
    const filtered = bucket.filter((item) => {
      if (
        query.customer_name &&
        !item.customer_name.toLowerCase().includes(String(query.customer_name).toLowerCase())
      ) {
        return false;
      }
      if (
        query.customer_phone &&
        !item.customer_phone.includes(String(query.customer_phone))
      ) {
        return false;
      }
      if (
        query.service_name &&
        String(query.service_name) !== '-999' &&
        String(query.service_name) !== '全部' &&
        item.service_name !== String(query.service_name)
      ) {
        return false;
      }
      if (
        query.status &&
        String(query.status) !== '-999' &&
        item.status !== String(query.status)
      ) {
        return false;
      }
      return true;
    });

    const page = Math.max(1, Number(query.page) || 1);
    const size = Math.max(1, Number(query.size) || 50);
    const start = (page - 1) * size;
    return {
      list: filtered.slice(start, start + size),
      total: filtered.length,
    };
  },

  getBooking(projKey: string, bookingId: string): BookingRecord | undefined {
    return this.getBookingsBucket(projKey).find((b) => b.booking_id === bookingId);
  },

  createBooking(projKey: string, payload: Partial<BookingRecord>): BookingRecord {
    const bucket = this.getBookingsBucket(projKey);
    const matchedService = this.getServicesBucket(projKey).find(
      (s) => s.service_name === payload.service_name,
    );
    const record: BookingRecord = {
      booking_id: `BK-${Date.now().toString().slice(-8)}`,
      proj_key: projKey,
      customer_name: String(payload.customer_name || '未命名客户'),
      customer_phone: String(payload.customer_phone || '13800000000'),
      service_name: String(payload.service_name || '常规预约服务'),
      appointment_time: String(payload.appointment_time || '2026-12-30 10:00'),
      fee:
        payload.fee !== undefined && payload.fee !== null
          ? Number(payload.fee)
          : matchedService?.price ?? 100,
      status: String(payload.status || '待确认'),
      remark: String(payload.remark || ''),
      create_time: nowText(),
    };
    bucket.unshift(record);
    return record;
  },

  updateBooking(projKey: string, payload: Partial<BookingRecord>): BookingRecord | null {
    const bucket = this.getBookingsBucket(projKey);
    const idx = bucket.findIndex((b) => b.booking_id === payload.booking_id);
    if (idx === -1) return null;
    bucket[idx] = {
      ...bucket[idx],
      ...payload,
      fee:
        payload.fee !== undefined ? Number(payload.fee) : bucket[idx].fee,
    };
    return bucket[idx];
  },

  deleteBooking(projKey: string, bookingId: string): boolean {
    const bucket = this.getBookingsBucket(projKey);
    const idx = bucket.findIndex((b) => b.booking_id === bookingId);
    if (idx === -1) return false;
    bucket.splice(idx, 1);
    return true;
  },

  listServices(
    projKey: string,
    query: {
      page?: number | string;
      size?: number | string;
      service_name?: string;
      provider_name?: string;
    },
  ) {
    const bucket = this.getServicesBucket(projKey);
    const filtered = bucket.filter((item) => {
      if (
        query.service_name &&
        !item.service_name.toLowerCase().includes(String(query.service_name).toLowerCase())
      ) {
        return false;
      }
      if (
        query.provider_name &&
        !item.provider_name.toLowerCase().includes(String(query.provider_name).toLowerCase())
      ) {
        return false;
      }
      return true;
    });

    const page = Math.max(1, Number(query.page) || 1);
    const size = Math.max(1, Number(query.size) || 50);
    const start = (page - 1) * size;
    return {
      list: filtered.slice(start, start + size),
      total: filtered.length,
    };
  },

  getService(projKey: string, serviceId: string): ServiceItemRecord | undefined {
    return this.getServicesBucket(projKey).find((s) => s.service_id === serviceId);
  },

  createService(projKey: string, payload: Partial<ServiceItemRecord>): ServiceItemRecord {
    const bucket = this.getServicesBucket(projKey);
    const record: ServiceItemRecord = {
      service_id: `SRV-${Date.now().toString().slice(-6)}`,
      proj_key: projKey,
      service_name: String(payload.service_name || '新服务项目'),
      provider_name: String(payload.provider_name || '值班专家'),
      duration_min: Number(payload.duration_min ?? 45),
      price: Number(payload.price ?? 100),
      quota: Number(payload.quota ?? 20),
    };
    bucket.unshift(record);
    return record;
  },

  updateService(projKey: string, payload: Partial<ServiceItemRecord>): ServiceItemRecord | null {
    const bucket = this.getServicesBucket(projKey);
    const idx = bucket.findIndex((s) => s.service_id === payload.service_id);
    if (idx === -1) return null;
    bucket[idx] = {
      ...bucket[idx],
      ...payload,
      duration_min:
        payload.duration_min !== undefined ? Number(payload.duration_min) : bucket[idx].duration_min,
      price: payload.price !== undefined ? Number(payload.price) : bucket[idx].price,
      quota: payload.quota !== undefined ? Number(payload.quota) : bucket[idx].quota,
    };
    return bucket[idx];
  },

  deleteService(projKey: string, serviceId: string): boolean {
    const bucket = this.getServicesBucket(projKey);
    const idx = bucket.findIndex((s) => s.service_id === serviceId);
    if (idx === -1) return false;
    bucket.splice(idx, 1);
    return true;
  },

  getServiceEnumList(projKey: string) {
    const services = this.getServicesBucket(projKey);
    return [
      { label: '全部项目', value: '' },
      ...services.map((s) => ({
        label: s.service_name,
        value: s.service_name,
      })),
    ];
  },

  getStats(projKey: string) {
    const bookings = this.getBookingsBucket(projKey);
    const services = this.getServicesBucket(projKey);
    const pendingCount = bookings.filter((b) => b.status === '待确认').length;
    const confirmedCount = bookings.filter((b) => b.status === '已确认').length;
    const completedCount = bookings.filter((b) => b.status === '已完成').length;
    const totalRevenue = bookings
      .filter((b) => b.status !== '已取消')
      .reduce((sum, b) => sum + Number(b.fee || 0), 0);

    return {
      projKey,
      totalBookings: bookings.length,
      pendingCount,
      confirmedCount,
      completedCount,
      serviceCount: services.length,
      totalRevenue,
      recentBookings: bookings.slice(0, 5),
      services,
    };
  },
};


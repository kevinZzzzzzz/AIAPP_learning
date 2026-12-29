import {
  Body,
  Controller,
  Delete,
  Get,
  Post,
  Put,
  Query,
  Req,
} from '@nestjs/common';
import { BaseController } from '@fsiaonma/elpis/nest';
import type { Request } from 'express';
import { AppointmentRepository } from '../store/appointment-data';

type ProjRequest = Request & { projKey?: string };

@Controller('api/proj/service-item')
export class ServiceItemController extends BaseController {
  @Get('list')
  getList(@Req() req: ProjRequest, @Query() query: Record<string, string>) {
    const projKey = req.projKey || 'clinic';
    const { list, total } = AppointmentRepository.listServices(projKey, query);
    return this.success(list, { total, projKey });
  }

  @Get()
  getDetail(@Req() req: ProjRequest, @Query('service_id') serviceId: string) {
    const projKey = req.projKey || 'clinic';
    const item = AppointmentRepository.getService(projKey, serviceId);
    if (!item) {
      return this.fail(`未找到服务项目: ${serviceId}`, 40400);
    }
    return this.success(item);
  }

  @Post()
  create(@Req() req: ProjRequest, @Body() body: Record<string, unknown>) {
    const projKey = req.projKey || 'clinic';
    return this.success(AppointmentRepository.createService(projKey, body));
  }

  @Put()
  update(@Req() req: ProjRequest, @Body() body: Record<string, unknown>) {
    const projKey = req.projKey || 'clinic';
    const updated = AppointmentRepository.updateService(projKey, body);
    if (!updated) {
      return this.fail('服务项目不存在', 40400);
    }
    return this.success(updated);
  }

  @Delete()
  remove(@Req() req: ProjRequest, @Body() body: { service_id?: string }) {
    const projKey = req.projKey || 'clinic';
    if (!body?.service_id) {
      return this.fail('缺少 service_id', 442);
    }
    const ok = AppointmentRepository.deleteService(projKey, body.service_id);
    return this.success({ deleted: ok, service_id: body.service_id });
  }
}

@Controller('api/health')
export class HealthController extends BaseController {
  @Get()
  check() {
    return this.success({
      framework: '@fsiaonma/elpis',
      service: 'elpis-ai-appointment',
      status: 'UP',
      timestamp: new Date().toISOString(),
    });
  }
}


import { Module } from '@nestjs/common';
import {
  HealthController,
  ServiceItemController,
} from './service-item.controller';

@Module({
  controllers: [ServiceItemController, HealthController],
})
export class ServiceItemModule {}


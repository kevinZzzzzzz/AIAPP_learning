import React, { lazy } from 'react';
import { useRoutes, Navigate, type RouteObject as ReactRouterRouteObject } from 'react-router-dom';
import LazyLoad from './LazyLoad';
import DefaultLayout from '@/layout/Default';

export interface MetaProps {
  keepAlive?: boolean;
  requiresAuth?: boolean;
  title: string;
  key?: string;
}

export type RouteObject = ReactRouterRouteObject & {
  children?: RouteObject[];
  meta?: MetaProps;
};

/**
 * 应用路由表配置（基于 kevinzzz-cli react-ts-vite 路由懒加载结构）
 */
const Router: React.FC = () => {
  const routesConfig: RouteObject[] = [
    {
      path: '/',
      element: <Navigate to="/home" replace />,
    },
    {
      path: '/home',
      element: (
        <DefaultLayout>
          {LazyLoad(lazy(() => import(/* webpackChunkName: "bi-home" */ '@/pages/Home/index')))}
        </DefaultLayout>
      ),
      meta: {
        title: 'DataPulse BI 看板',
        key: 'home',
      },
    },
    {
      path: '/404',
      element: LazyLoad(lazy(() => import(/* webpackChunkName: "404" */ '@/pages/404/index'))),
      meta: {
        title: '页面不存在',
        key: '404',
      },
    },
    {
      path: '*',
      element: <Navigate to="/404" replace />,
    },
  ];

  return useRoutes(routesConfig);
};

export default Router;

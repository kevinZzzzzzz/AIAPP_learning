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
          {LazyLoad(lazy(() => import(/* webpackChunkName: "helm-home" */ '@/pages/Home/index')))}
        </DefaultLayout>
      ),
      meta: {
        title: 'CodeHelm 多智能体流水线',
        key: 'home',
      },
    },
    {
      path: '/404',
      element: LazyLoad(lazy(() => import(/* webpackChunkName: "404" */ '@/pages/404/index'))),
      meta: {
        title: '404',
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

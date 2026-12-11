import React, { lazy } from 'react';
import { useRoutes, Navigate } from 'react-router-dom';
import LazyLoad from './LazyLoad';
import DefaultLayout from '@/layout/Default';

const Router: React.FC = () => {
  return useRoutes([
    { path: '/', element: <Navigate to="/home" replace /> },
    {
      path: '/home',
      element: <DefaultLayout>{LazyLoad(lazy(() => import('@/pages/Home/index')))}</DefaultLayout>,
    },
    {
      path: '/404',
      element: LazyLoad(lazy(() => import('@/pages/404/index'))),
    },
    { path: '*', element: <Navigate to="/404" replace /> },
  ]);
};

export default Router;


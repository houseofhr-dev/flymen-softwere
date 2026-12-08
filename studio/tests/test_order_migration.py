from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone


class OrderStageMigrationTests(TransactionTestCase):
    def test_existing_stage_names_progress_and_expense_history_are_preserved(self):
        before=[('studio','0011_existing_fabric_colors')]
        after=[('studio','0013_order_stage_identity')]
        executor=MigrationExecutor(connection)
        executor.migrate(before)
        try:
            apps=executor.loader.project_state(before).apps
            Account=apps.get_model('studio','Account');Order=apps.get_model('studio','Order')
            Stage=apps.get_model('studio','StageDefinition');OrderStage=apps.get_model('studio','OrderStage')
            Payment=apps.get_model('studio','Transaction')
            buyer=Account.objects.create(name='Migration buyer',kind='customer')
            bank=Account.objects.create(name='Migration bank',kind='company')
            definition=Stage.objects.filter(code='cutting').first() or Stage.objects.create(name='Cutting',code='cutting')
            definition.name='Cutting room';definition.save()
            orders=[]
            for name in ['Order A','Order B']:
                order=Order.objects.create(title=name,customer=buyer,due_on=timezone.localdate(),current_stage=definition,pricing_mode='production')
                stage=OrderStage.objects.create(order=order,definition=definition,position=1,state='active',notes='Keep my notes')
                orders.append((order.pk,stage.pk))
            payment=Payment.objects.create(kind='payment',from_account=bank,to_account=buyer,amount='123.45',order_id=orders[0][0],stage_id=orders[0][1])
            executor=MigrationExecutor(connection);executor.migrate(after)
            apps=executor.loader.project_state(after).apps
            OrderStage=apps.get_model('studio','OrderStage');Payment=apps.get_model('studio','Transaction')
            self.assertEqual(list(OrderStage.objects.values_list('name','code','state','notes')),[('Cutting room','cutting','active','Keep my notes')]*2)
            first=OrderStage.objects.get(pk=orders[0][1]);first.name='Only A';first.save()
            self.assertEqual(OrderStage.objects.get(pk=orders[1][1]).name,'Cutting room')
            row=Payment.objects.get(pk=payment.pk)
            self.assertEqual(str(row.amount),'123.45');self.assertEqual(row.stage_id,first.pk)
            self.assertEqual(row.payment_mode,'cash');self.assertTrue(row.include_in_cost)
        finally:
            executor=MigrationExecutor(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())

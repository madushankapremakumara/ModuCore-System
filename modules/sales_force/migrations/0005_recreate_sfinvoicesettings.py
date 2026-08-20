# Generated migration to recreate SfInvoiceSettings model
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sales_force', '0004_delete_sfinvoicesettings'),
    ]

    operations = [
        migrations.CreateModel(
            name='SfInvoiceSettings',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('company_name', models.CharField(blank=True, default='', max_length=200)),
                ('address', models.TextField(blank=True, default='')),
                ('contact_number', models.CharField(blank=True, default='', max_length=50)),
                ('email', models.EmailField(blank=True, default='', max_length=254)),
                ('whatsapp_number', models.CharField(blank=True, default='', max_length=50)),
                ('website_url', models.URLField(blank=True, default='')),
                ('logo', models.ImageField(blank=True, null=True, upload_to='invoice_logos/')),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'verbose_name': 'Invoice Settings',
                'verbose_name_plural': 'Invoice Settings',
            },
        ),
    ]

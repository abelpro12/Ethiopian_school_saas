import uuid
from django.db import models
from django.core.exceptions import PermissionDenied


class SchoolStatus(models.TextChoices):
    PENDING_SETUP = 'PENDING_SETUP', 'Pending Setup'
    TRIAL = 'TRIAL', 'Trial'
    ACTIVE = 'ACTIVE', 'Active'
    SUSPENDED = 'SUSPENDED', 'Suspended'
    ARCHIVED = 'ARCHIVED', 'Archived'


class School(models.Model):
    CALENDAR_CHOICES = [
        ('ETHIOPIAN', 'Ethiopian Calendar'),
        ('GREGORIAN', 'Gregorian Calendar'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    subdomain = models.SlugField(max_length=100, unique=True)
    code = models.CharField(max_length=50, unique=True)
    motto = models.CharField(max_length=255, blank=True, null=True)
    phone = models.CharField(max_length=50, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    region = models.CharField(max_length=100, blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    woreda = models.CharField(max_length=100, blank=True, null=True)
    currency = models.CharField(max_length=10, default='ETB')
    logo = models.ImageField(upload_to='school_logos/', blank=True, null=True)
    stamp = models.ImageField(upload_to='school_stamps/', blank=True, null=True)
    calendar_preference = models.CharField(max_length=20, choices=CALENDAR_CHOICES, default='ETHIOPIAN')
    status = models.CharField(max_length=20, choices=SchoolStatus.choices, default=SchoolStatus.PENDING_SETUP)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.name} ({self.code})"

    @property
    def display_status(self):
        if not self.is_active or self.status == SchoolStatus.SUSPENDED:
            return {'label': 'Suspended', 'badge': 'badge-red'}
        if self.status == SchoolStatus.ARCHIVED:
            return {'label': 'Archived', 'badge': 'badge-gray'}
        
        sub = getattr(self, 'subscription', None)
        if sub:
            sub.sync_status()
            if not sub.is_usable():
                return {'label': 'Expired', 'badge': 'badge-red'}
            if sub.status == 'GRACE_PERIOD':
                return {'label': 'Grace Period', 'badge': 'badge-yellow'}
            if sub.status == 'TRIAL':
                return {'label': f'Trial ({sub.days_remaining}d)', 'badge': 'badge-blue'}
            if sub.status == 'ACTIVE':
                return {'label': 'Active', 'badge': 'badge-green'}
        else:
            return {'label': 'No Subscription', 'badge': 'badge-red'}
                
        if self.is_active:
            return {'label': 'Active', 'badge': 'badge-green'}
        return {'label': self.get_status_display(), 'badge': 'badge-gray'}

    @property
    def subscription_safe(self):
        try:
            return self.subscription
        except Exception:
            return None


class SchoolDomain(models.Model):
    domain = models.CharField(max_length=255, unique=True)
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='domains')
    is_primary = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.domain} -> {self.school.name}"


class TenantQuerySet(models.QuerySet):
    def for_school(self, school):
        if school is None:
            return self.none()
        return self.filter(school=school)

    def _validate_batch_tenant_consistency(self, objs, is_update=False, update_fields=None):
        if not objs:
            return
        from django.core.exceptions import ValidationError

        first_school_id = getattr(objs[0], 'school_id', None)
        if not first_school_id:
            raise ValidationError(f"Every object in {self.model.__name__} bulk operation must have an explicit school assigned.")

        for idx, obj in enumerate(objs):
            sid = getattr(obj, 'school_id', None)
            if not sid:
                raise ValidationError(f"Object at index {idx} in {self.model.__name__} bulk operation is missing a school reference.")
            if sid != first_school_id:
                raise ValidationError(f"Mixed-tenant batch rejected: Object at index {idx} belongs to school '{sid}', but batch started with school '{first_school_id}'.")

        # Discover FK fields to inspect
        tenant_fk_fields = []
        for f in self.model._meta.concrete_model._meta.get_fields():
            if f.is_relation and f.many_to_one and f.name != 'school':
                if is_update and update_fields and f.name not in update_fields and f.attname not in update_fields:
                    continue
                rel_m = f.related_model
                if hasattr(rel_m, '_meta') and any(field.name == 'school' for field in rel_m._meta.get_fields()):
                    tenant_fk_fields.append(f)

        for field in tenant_fk_fields:
            rel_ids = set()
            for obj in objs:
                cached = getattr(obj, field.name, None) if hasattr(obj, field.name) else None
                if cached and hasattr(cached, 'school_id'):
                    if cached.school_id is not None and cached.school_id != first_school_id:
                        raise ValidationError(
                            f"Cross-tenant foreign key violation on '{self.model.__name__}.{field.name}': "
                            f"assigned {field.related_model.__name__} belongs to school '{cached.school_id}', expected '{first_school_id}'."
                        )
                val = getattr(obj, field.attname)
                if val is not None:
                    rel_ids.add(val)

            if rel_ids:
                invalid_ids = list(
                    field.related_model.objects.filter(pk__in=rel_ids)
                    .exclude(school_id=first_school_id)
                    .exclude(school_id__isnull=True)
                    .values_list('pk', flat=True)
                )
                if invalid_ids:
                    raise ValidationError(
                        f"Cross-tenant foreign key violation on '{self.model.__name__}.{field.name}': "
                        f"related {field.related_model.__name__} IDs {invalid_ids} do not belong to school '{first_school_id}'."
                    )

    def bulk_create(self, objs, *args, **kwargs):
        self._validate_batch_tenant_consistency(objs, is_update=False)
        return super().bulk_create(objs, *args, **kwargs)

    def bulk_update(self, objs, fields, *args, **kwargs):
        from django.core.exceptions import ValidationError
        if fields and ('school' in fields or 'school_id' in fields):
            raise ValidationError("Modifying tenant 'school' association via bulk_update is prohibited.")
        self._validate_batch_tenant_consistency(objs, is_update=True, update_fields=fields)
        return super().bulk_update(objs, fields, *args, **kwargs)

    def update(self, **kwargs):
        from django.core.exceptions import ValidationError
        if 'school' in kwargs or 'school_id' in kwargs:
            raise ValidationError("Modifying tenant 'school' association via update() is prohibited.")

        for key, val in kwargs.items():
            if val is None:
                continue
            field_name = key[:-3] if key.endswith('_id') else key
            try:
                f = self.model._meta.get_field(field_name)
            except Exception:
                continue

            if f.is_relation and f.many_to_one and f.name != 'school':
                rel_m = f.related_model
                if hasattr(rel_m, '_meta') and any(field.name == 'school' for field in rel_m._meta.get_fields()):
                    target_school_id = None
                    if hasattr(val, 'school_id'):
                        target_school_id = val.school_id
                    elif hasattr(val, 'pk'):
                        target_school_id = getattr(val, 'school_id', None)
                    else:
                        target_school_id = rel_m.objects.filter(pk=val).values_list('school_id', flat=True).first()

                    if target_school_id is not None:
                        if self.exclude(school_id=target_school_id).exists():
                            raise ValidationError(
                                f"Cross-tenant foreign key violation on '{self.model.__name__}.update({key}=...)': "
                                f"target {rel_m.__name__} belongs to school '{target_school_id}', conflicting with queryset tenant scope."
                            )

        return super().update(**kwargs)


class TenantManager(models.Manager):
    def get_queryset(self):
        return TenantQuerySet(self.model, using=self._db)

    def for_school(self, school):
        return self.get_queryset().for_school(school)


class TenantAwareModel(models.Model):
    """
    Abstract model enforcing explicit tenant isolation.
    Every tenant model inherits from this class.
    """
    school = models.ForeignKey(School, on_delete=models.CASCADE, db_index=True, related_name="%(class)s_objects")

    objects = TenantManager()

    class Meta:
        abstract = True

    def clean(self):
        super().clean()
        from django.core.exceptions import ValidationError
        if not self.school_id:
            raise ValidationError("TenantAwareModel requires an explicit school reference.")

        for field in self._meta.concrete_model._meta.get_fields():
            if field.is_relation and field.many_to_one and field.name != 'school':
                rel_model = field.related_model
                if hasattr(rel_model, '_meta') and any(f.name == 'school' for f in rel_model._meta.get_fields()):
                    rel_val = getattr(self, field.attname)
                    if rel_val is not None:
                        cached = getattr(self, field.name, None) if hasattr(self, field.name) else None
                        if cached and hasattr(cached, 'school_id'):
                            if cached.school_id is not None and cached.school_id != self.school_id:
                                raise ValidationError({
                                    field.name: f"{field.verbose_name or field.name} does not belong to the same school tenant."
                                })
                        else:
                            rel_sid = rel_model.objects.filter(pk=rel_val).values_list('school_id', flat=True).first()
                            if rel_sid is not None and rel_sid != self.school_id:
                                raise ValidationError({
                                    field.name: f"{field.verbose_name or field.name} does not belong to the same school tenant."
                                })

    def save(self, *args, **kwargs):
        if not self.school_id:
            raise ValueError("TenantAwareModel requires an explicit school reference before saving.")
        self.clean()
        super().save(*args, **kwargs)

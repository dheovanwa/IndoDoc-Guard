from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DocTypeLiteral = Literal["KTP", "NPWP", "FAKTUR_PAJAK", "VENDOR_INVOICE", "UNKNOWN"]


class KTPData(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    nik: str | None = None
    nama: str | None = None
    tempat_tgl_lahir: str | None = None
    jenis_kelamin: str | None = None
    alamat: str | None = None
    rt_rw: str | None = None
    kel_desa: str | None = None
    kecamatan: str | None = None
    agama: str | None = None
    status_perkawinan: str | None = None
    pekerjaan: str | None = None
    kewarganegaraan: str | None = None
    berlaku_hingga: str | None = None


class NPWPData(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    npwp: str | None = None
    nama_wajib_pajak: str | None = None
    nik: str | None = None
    alamat: str | None = None
    kpp: str | None = None
    tanggal_terdaftar: str | None = None


class FakturPajakData(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    nomor_seri_faktur: str | None = None
    tanggal_faktur: str | None = None
    nama_pkp: str | None = None
    npwp_pkp: str | None = None
    nama_pembeli: str | None = None
    npwp_pembeli: str | None = None
    harga_jual: float | None = None
    potongan_harga: float = 0.0
    uang_muka: float = 0.0
    dpp: float | None = None
    ppn: float | None = None
    ppnbm: float = 0.0
    grand_total: float | None = None


class InvoiceLineItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    description: str
    quantity: float | None = None
    unit_price: float | None = None
    amount: float


class VendorInvoiceData(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    invoice_number: str | None = None
    invoice_date: str | None = None
    due_date: str | None = None
    vendor_name: str | None = None
    vendor_npwp: str | None = None
    buyer_name: str | None = None
    currency: str = "IDR"
    line_items: list[InvoiceLineItem] = Field(default_factory=list)
    subtotal: float | None = None
    discount: float = 0.0
    tax: float = 0.0
    grand_total: float | None = None


class ExtractionOutput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    doc_type: DocTypeLiteral = "UNKNOWN"
    ktp: KTPData | None = None
    npwp: NPWPData | None = None
    faktur_pajak: FakturPajakData | None = None
    vendor_invoice: VendorInvoiceData | None = None

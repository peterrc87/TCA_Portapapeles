# -*- coding: utf-8 -*-
# Copyright (C) 2026 Peter Reina <peterrc87@gmail.com>
# Basado en zPortapapeles de Héctor J. Benítez Corredera <xebolax@gmail.com>
# This file is covered by the GNU General Public License.

import api
import ui
import wx
import nvwave
from tones import beep
from threading import Thread, Lock
from time import sleep
import os
import sys
import ctypes
import time
from ctypes.wintypes import BOOL, HWND, HANDLE, HGLOBAL, UINT, LPVOID
from ctypes import c_size_t as SIZE_T
from typing import (Any, Callable, Dict, List, Iterable, Tuple) 
dirAddonPath=os.path.dirname(__file__)
sys.path.append(dirAddonPath)
import trans_clipboard as Trans
del sys.path[-1]
from . import ajustes

class ClipboardFormat:
    CF_TEXT = 1
    CF_BITMAP = 2
    CF_METAFILEPICT = 3
    CF_SYLK = 4
    CF_DIF = 5
    CF_TIFF = 6
    CF_OEMTEXT = 7
    CF_DIB = 8
    CF_PALETTE = 9
    CF_PENDATA = 10
    CF_RIFF = 11
    CF_WAVE = 12
    CF_UNICODETEXT = 13
    CF_ENHMETAFILE = 14
    CF_HDROP = 15
    CF_LOCALE = 16
    CF_DIBV5 = 17
    CF_MAX = 18
    CF_HTML = ctypes.windll.user32.RegisterClipboardFormatW("HTML Format")

# Solución extraida de https://stackoverflow.com/questions/579687/how-do-i-copy-a-string-to-the-clipboard
# Me gusta más esta forma que la interna de NVDA o la de wxpython para manejar el portapapeles, es mas directa con el sistema.

OpenClipboard = ctypes.windll.user32.OpenClipboard
OpenClipboard.argtypes = HWND,
OpenClipboard.restype = BOOL
EmptyClipboard = ctypes.windll.user32.EmptyClipboard
EmptyClipboard.restype = BOOL
GetClipboardData = ctypes.windll.user32.GetClipboardData
GetClipboardData.argtypes = UINT,
GetClipboardData.restype = HANDLE
SetClipboardData = ctypes.windll.user32.SetClipboardData
SetClipboardData.argtypes = UINT, HANDLE
SetClipboardData.restype = HANDLE
CloseClipboard = ctypes.windll.user32.CloseClipboard
CloseClipboard.restype = BOOL
EnumClipboardFormats = ctypes.windll.user32.EnumClipboardFormats
EnumClipboardFormats.argtypes = UINT,
EnumClipboardFormats.restype = UINT
GetClipboardFormatNameW = ctypes.windll.user32.GetClipboardFormatNameW
GetClipboardFormatNameW.argtypes = UINT, ctypes.c_wchar_p, ctypes.c_int
GetClipboardFormatNameW.restype = ctypes.c_int
CF_UNICODETEXT = 13
IsClipboardFormatAvailable = ctypes.windll.user32.IsClipboardFormatAvailable
IsClipboardFormatAvailable.argtypes = UINT,
IsClipboardFormatAvailable.restype = BOOL
GetClipboardSequenceNumber = ctypes.windll.user32.GetClipboardSequenceNumber
GetClipboardSequenceNumber.restype = UINT

DragQueryFileW = ctypes.windll.shell32.DragQueryFileW
DragQueryFileW.argtypes = HANDLE, UINT, ctypes.c_wchar_p, UINT
DragQueryFileW.restype = UINT

GlobalAlloc = ctypes.windll.kernel32.GlobalAlloc
GlobalAlloc.argtypes = UINT, SIZE_T
GlobalAlloc.restype = HGLOBAL
GlobalLock = ctypes.windll.kernel32.GlobalLock
GlobalLock.argtypes = HGLOBAL,
GlobalLock.restype = LPVOID
GlobalUnlock = ctypes.windll.kernel32.GlobalUnlock
GlobalUnlock.argtypes = HGLOBAL,
GlobalSize = ctypes.windll.kernel32.GlobalSize
GlobalSize.argtypes = HGLOBAL,
GlobalSize.restype = SIZE_T
GlobalFree = ctypes.windll.kernel32.GlobalFree
GlobalFree.argtypes = HGLOBAL,
GlobalFree.restype = HGLOBAL

GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040

unicode_type = type(u'')

# Variable global para ignorar la próxima copia (útil para evitar conflictos con otros complementos)
# Usamos un timestamp para que expire automáticamente (ej. 2 segundos)
ignore_next_copy_time = 0

def ignore_next_copy():
	global ignore_next_copy_time
	ignore_next_copy_time = time.time()

def clean():
	# Función para borrar el portapapeles
	try:
		if OpenClipboard(None):
			EmptyClipboard()
			CloseClipboard()
	except Exception as e:
		try:
			ui.message(f"Error al limpiar el portapapeles: {str(e)}")
		except:
			pass

def get_full_data():
	"""Obtiene todos los formatos disponibles del portapapeles para el historial."""
	data = {'formats': {}}
	file_names = []
	
	try:
		# Aumentamos a 10 intentos con 10ms entre ellos para dar tiempo a aplicaciones pesadas (Electron/Web)
		for _ in range(10):
			if OpenClipboard(None):
				break
			sleep(0.01)
		else:
			return None
			
		try:
			# Primero obtenemos el texto plano obligatorio para la vista previa
			if IsClipboardFormatAvailable(CF_UNICODETEXT):
				handle = GetClipboardData(CF_UNICODETEXT)
				if handle:
					pcontents = GlobalLock(handle)
					if pcontents:
						size = GlobalSize(handle)
						raw_data = ctypes.create_string_buffer(size)
						ctypes.memmove(raw_data, pcontents, size)
						data['text'] = raw_data.raw.decode('utf-16le').rstrip(u'\0')
						GlobalUnlock(handle)
			
			# Enumeramos todos los formatos disponibles para capturar la máxima fidelidad
			fmt = EnumClipboardFormats(0)
			while fmt != 0:
				# Evitamos formatos que no son HGLOBAL (como bitmaps) o que son problemáticos
				# Formatos no-global: CF_BITMAP(2), CF_PALETTE(9), CF_METAFILEPICT(3), CF_ENHMETAFILE(14)
				if fmt not in [2, 3, 9, 14]:
					handle = GetClipboardData(fmt)
					if handle:
						pcontents = GlobalLock(handle)
						if pcontents:
							size = GlobalSize(handle)
							if 0 < size < 10 * 1024 * 1024: # Límite de 10MB
								raw_bytes = (ctypes.c_char * size).from_address(pcontents).raw
								data['formats'][fmt] = raw_bytes
								
								# Si es CF_HDROP, extraemos los nombres de archivo para el feedback
								if fmt == 15: # CF_HDROP
									count = DragQueryFileW(handle, 0xFFFFFFFF, None, 0)
									for i in range(count):
										length = DragQueryFileW(handle, i, None, 0)
										buf = ctypes.create_unicode_buffer(length + 1)
										DragQueryFileW(handle, i, buf, length + 1)
										file_names.append(buf.value)
										
							GlobalUnlock(handle)
				fmt = EnumClipboardFormats(fmt)
				
		finally:
			CloseClipboard()
	except:
		pass
	
	if 'text' not in data and not data['formats']:
		return None
		
	# Si tenemos archivos, los mostramos en el texto
	if file_names:
		if len(file_names) == 1:
			data['text'] = os.path.basename(file_names[0])
		else:
			data['text'] = f"({len(file_names)}) Archivos: " + ", ".join([os.path.basename(f) for f in file_names])
	elif 'text' not in data:
		data['text'] = "(Contenido con formato)"
		
	return data

def put_full_data(data):
	"""Restaura todos los formatos guardados al portapapeles."""
	if not data or 'formats' not in data:
		return put(data.get('text') if isinstance(data, dict) else data)
		
	try:
		for _ in range(10):
			if OpenClipboard(None):
				break
			sleep(0.01)
		else:
			return False
			
		try:
			EmptyClipboard()
			for fmt, raw_bytes in data['formats'].items():
				handle = GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(raw_bytes))
				if handle:
					pcontents = GlobalLock(handle)
					if pcontents:
						ctypes.memmove(pcontents, raw_bytes, len(raw_bytes))
						GlobalUnlock(handle)
						SetClipboardData(fmt, handle)
			return True
		finally:
			CloseClipboard()
	except:
		return False

def get():
	# Función para obtener el contenido del portapapeles (Texto o Archivos)
	text = None
	try:
		# Verificamos qué formatos hay disponibles sin abrir el portapapeles
		# Esto es mucho más rápido y evita conflictos innecesarios
		isText = IsClipboardFormatAvailable(CF_UNICODETEXT)
		isFiles = IsClipboardFormatAvailable(ClipboardFormat.CF_HDROP)
		
		if not isText and not isFiles:
			return None
			
		# Intentamos abrir el portapapeles con reintentos moderados
		# 10 intentos de 5ms es un equilibrio seguro
		for _ in range(10):
			if OpenClipboard(None):
				break
			sleep(0.005)
		else:
			return None
			
		try:
			if isFiles:
				handle = GetClipboardData(15) # CF_HDROP
				if handle:
					count = DragQueryFileW(handle, 0xFFFFFFFF, None, 0)
					file_names = []
					for i in range(count):
						length = DragQueryFileW(handle, i, None, 0)
						buf = ctypes.create_unicode_buffer(length + 1)
						DragQueryFileW(handle, i, buf, length + 1)
						file_names.append(os.path.basename(buf.value))
					
					if file_names:
						if len(file_names) == 1:
							text = file_names[0]
						else:
							text = f"({len(file_names)}) Archivos: " + ", ".join(file_names)
			
			if not text and isText:
				handle = GetClipboardData(CF_UNICODETEXT)
				if handle:
					pcontents = GlobalLock(handle)
					if pcontents:
						size = GlobalSize(handle)
						if size > 0:
							raw_data = ctypes.create_string_buffer(size)
							ctypes.memmove(raw_data, pcontents, size)
							text = raw_data.raw.decode('utf-16le').rstrip(u'\0')
						GlobalUnlock(handle)
		finally:
			CloseClipboard()
	except:
		pass
	return text

def put(text):
	# Función para pegar contenido al portapapeles
	if text is None:
		return False
		
	try:
		if not isinstance(text, unicode_type):
			text = text.decode('mbcs')
		data = text.encode('utf-16le')
		
		# Intentamos abrir el portapapeles con reintentos moderados
		for _ in range(10):  # Aumentamos a 10 intentos
			if OpenClipboard(None):
				break
			sleep(0.01)  # Aumentamos a 10ms entre intentos
		else:
			return False  # Si no podemos abrir el portapapeles después de 10 intentos, devolvemos False
			
		try:
			EmptyClipboard()
			handle = GlobalAlloc(GMEM_MOVEABLE | GMEM_ZEROINIT, len(data) + 2)
			if not handle:
				return False
				
			pcontents = GlobalLock(handle)
			if not pcontents:
				GlobalFree(handle)
				return False
				
			ctypes.memmove(pcontents, data, len(data))
			GlobalUnlock(handle)
			SetClipboardData(CF_UNICODETEXT, handle)
			return True
		finally:
			CloseClipboard()
	except Exception as e:
		try:
			# Nos aseguramos de cerrar el portapapeles en caso de error
			CloseClipboard()
		except:
			pass
		return False

def GetDictKeyName(theDict, theValue, start: str = None):
	for key, value in theDict.items():
		if theValue == value and ((start and key.startswith(start)) or True):
			return key
	return ''

def get_sequence():
	try:
		return GetClipboardSequenceNumber()
	except:
		return 0

def detect():
	try:
		return bool(IsClipboardFormatAvailable(CF_UNICODETEXT))
	except:
		return False

def talk(text):
	# Función para mandar mensaje de lo copiado fuera del hilo de tiempo
#	traducir = traductor.translate(datos['description'], ajustes.langDict.get(ajustes.tempLang))
	ui.message(text)

def talkLang(text):
	# Función para mandar mensaje de lo copiado fuera del hilo de tiempo
	try:
		lang = ajustes.langDict.get(ajustes.langTrans)
		if lang:
			traducir = Trans.translate(text, lang)
			wx.CallAfter(ui.message, traducir)
	except:
		pass

class ClipMonitor(Thread):
# Clase de hilo con tiempo para monitorizar el contenido del portapapeles y actuar en consecuencia
	def __init__(self, tiempo, *args, **kwargs):
		Thread.__init__(self, *args, **kwargs)

		self.tiempo = tiempo
		self.__borrado = ""
		self.__historial = []
		self.__flag = True
		self.pausa = False
		self.__candado = Lock()
		self.fichero = os.path.join(os.path.dirname(__file__), "Sonidos", "historial.wav")
		self.banderaHabla = False
		self.ultimoClipboard = ""
		self.clipTemp = ""
		self._seq = GetClipboardSequenceNumber()

	def run(self):
		while self.__flag:
			try:
				seq = GetClipboardSequenceNumber()
				if seq == self._seq:
					sleep(0.02)
					continue
				
				self._seq = seq
				
				# Obtenemos los datos completos (texto + formatos)
				full_data = get_full_data()
				if full_data is None:
					sleep(self.tiempo / 2)
					continue
				
				clip_text = full_data.get('text', "")
				has_formats = len(full_data.get('formats', {})) > 0
				
				# Validación estricta: No añadir si no hay texto significativo Y no hay formatos
				# Ignoramos si el texto es solo espacios, saltos de línea o está vacío
				if not clip_text.strip() and not has_formats:
					sleep(self.tiempo / 2)
					continue
				
				# Caso especial para echo off | clip o limpiezas similares
				# A veces mandan la palabra "off" o similares en procesos de limpieza
				# Localización para español e inglés
				cleaned_text = clip_text.strip().lower()
				if cleaned_text in ["off", "echo off", "echo está desactivado.", "echo está desactivado", "echo is off.", "echo is off"] and not has_formats:
					sleep(self.tiempo / 2)
					continue

				try:
					# Usamos un bloque try-finally para asegurar que el candado siempre se libere
					self.__candado.acquire()
					
					if self.pausa:
						continue

					# Verificamos si hay una señal de ignorar activa
					global ignore_next_copy_time
					if ignore_next_copy_time > 0:
						if time.time() - ignore_next_copy_time < 2.0:
							ignore_next_copy_time = 0
							continue
						else:
							ignore_next_copy_time = 0
							
					# Verificamos el foco actual para evitar conflictos con el corrector
					try:
						obj = api.getFocusObject()
						if obj:
							# Detección específica por nombre de archivo del módulo (más fiable)
							app = getattr(obj, 'appModule', None)
							appName = getattr(app, 'appName', "").lower() if app else ""
							windowClass = getattr(obj, 'windowClassName', "").lower()
							
							# El corrector ortográfico suele tener "corrector" en su appName o clase
							if "corrector" in appName or "corrector" in windowClass:
								continue
					except:
						pass
						
					# Verificamos usando solo el texto para la comparación
					if clip_text != self.clipTemp and clip_text != self.__borrado:
						# Si ya existe en el historial (buscamos por texto), lo movemos al principio
						# Nota: Para comparar objetos complejos en la lista, usamos una búsqueda personalizada
						index_to_remove = -1
						for i, item in enumerate(self.__historial):
							if (isinstance(item, dict) and item['text'] == clip_text) or (item == clip_text):
								index_to_remove = i
								break
						
						if index_to_remove != -1:
							self.__historial.pop(index_to_remove)
						
						# Añadimos los datos completos al principio
						self.__historial.insert(0, full_data)
						self.clipTemp = clip_text
						self.__borrado = ""
						
						# Mantener un límite razonable (ej. 50 elementos)
						if len(self.__historial) > 50:
							self.__historial.pop()
						
						# Configuramos para hablar si está activado
						if ajustes.talkPaste:
							self.banderaHabla = True
							self.ultimoClipboard = clip_text
							wx.CallAfter(self.onTalk)
							
						# Reproducimos sonido si está activado
						if ajustes.sndHistorial:
							# Ejecutamos el sonido directamente en el hilo para evitar retardo en la UI
							# y dar feedback instantáneo al usuario
							try:
								if os.path.exists(self.fichero):
									nvwave.playWaveFile(self.fichero)
								else:
									beep(1000, 50)
							except:
								# Fallback seguro al hilo principal si falla
								if os.path.exists(self.fichero):
									wx.CallAfter(nvwave.playWaveFile, self.fichero)
								else:
									wx.CallAfter(beep, 1000, 50)
					# Eliminamos el elif redundante ya que ahora se gestiona arriba
				finally:
					# Nos aseguramos de liberar el candado siempre
					if self.__candado.locked():
						self.__candado.release()
						
				sleep(0.02)
			except OSError:
				sleep(0.05)
			except Exception as e:
				try:
					ui.message(f"Error en el portapapeles: {str(e)}")
				except:
					pass
				sleep(0.1)

	def onTalk(self):
		if self.banderaHabla:
			talk(self.ultimoClipboard)
			self.banderaHabla = False

	def exist(self, listado, buscar):
		if not buscar in listado:
			return False
		return True

	@property # Esto es un getter. Sirve para acceder a la variable __historial que es interna y a la que no se puede acceder desde fuera del objeto. Se invoca con clipMonitor.historial
	def historial(self):
		self.__candado.acquire()
		h = self.__historial
		self.__candado.release()
		return h

	def borrar(self, valor):
		self.__candado.acquire()
		self.__borrado = self.__historial[valor]
		del self.__historial[valor]
		self.__candado.release()

	def borrarTodo(self):
		self.__candado.acquire()
		self.__borrado = self.__historial[0]
		del self.__historial[:]
		self.__candado.release()

	def pausar(self):
		self.__candado.acquire()
		self.pausa = True

	def reanudar(self):
		self.pausa = False
		self.__candado.release()

	def SetTimer(self, valor):
		self.__candado.acquire()
		self.tiempo = valor
		self.__candado.release()

	def kill(self):
		self.__flag = False

class ClipMonitorGame(Thread):
# Clase de hilo con tiempo para monitorizar el contenido del portapapeles y actuar en consecuencia
	def __init__(self, tiempo, *args, **kwargs):
		Thread.__init__(self, *args, **kwargs)

		self.tiempo = tiempo
		self.__flag = True
		self.pausa = False
		self.__candado = Lock()
		self.temp = ""
		self.temp1 = ""
		self._seq = GetClipboardSequenceNumber()
		
	def run(self):
		while self.__flag:
			try:
				seq = GetClipboardSequenceNumber()
				if seq == self._seq:
					sleep(0.1)
					continue
				
				self._seq = seq

				if self.pausa:
					continue

				# Verificamos si hay una señal de ignorar activa
				global ignore_next_copy_time
				if ignore_next_copy_time > 0:
					if time.time() - ignore_next_copy_time < 2.0:
						ignore_next_copy_time = 0
						continue
					else:
						ignore_next_copy_time = 0

				# Verificamos el foco actual para evitar conflictos con el corrector
				try:
					obj = api.getFocusObject()
					if obj:
						app = getattr(obj, 'appModule', None)
						appName = getattr(app, 'appName', "").lower() if app else ""
						windowClass = getattr(obj, 'windowClassName', "").lower()
						if "corrector" in appName or "corrector" in windowClass:
							continue
				except:
					pass

				# Pequeña pausa para permitir que la aplicación termine la operación de escritura
				# 0.1s es el estándar para no generar lag perceptible
				sleep(0.1)
				
				clip = get()
				if clip is None:
					sleep(self.tiempo / 2)
					continue
					
				# No procesar si el texto está vacío
				if not clip.strip():
					sleep(self.tiempo / 2)
					continue
					
				# Ignorar procesos de limpieza automáticos
				cleaned_clip = clip.strip().lower()
				if cleaned_clip in ["off", "echo off", "echo está desactivado.", "echo está desactivado", "echo is off.", "echo is off"]:
					sleep(self.tiempo / 2)
					continue
					
				try:
					# Usamos un bloque try-finally para asegurar que el candado siempre se libere
					self.__candado.acquire()
					self.temp = clip
					
					if self.temp != self.temp1:  # Si el contenido ha cambiado
						wx.CallAfter(self.onTalk, self.temp)
						self.temp1 = clip
				finally:
					# Nos aseguramos de liberar el candado siempre
					if self.__candado.locked():
						self.__candado.release()
						
				sleep(0.02)
			except OSError:
				sleep(0.05)
			except Exception as e:
				try:
					ui.message(f"Error en el portapapeles (Game): {str(e)}")
				except:
					pass
				sleep(0.1)

	def onTalk(self, texto):
		# Usamos un hilo daemon para que no bloquee si la aplicación se cierra
		Thread(target=talkLang, args=[texto], daemon=True).start()

	def pausar(self):
		try:
			self.__candado.acquire()
			self.pausa = True
		finally:
			if self.__candado.locked():
				self.__candado.release()

	def reanudar(self):
		try:
			self.__candado.acquire()
			self.pausa = False
		finally:
			if self.__candado.locked():
				self.__candado.release()

	def SetTimer(self, valor):
		try:
			self.__candado.acquire()
			self.tiempo = valor
		finally:
			if self.__candado.locked():
				self.__candado.release()

	def kill(self):
		self.__flag = False

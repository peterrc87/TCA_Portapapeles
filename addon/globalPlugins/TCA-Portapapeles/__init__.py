# -*- coding: utf-8 -*-
# Copyright (C) 2026 Peter Reina <peterrc87@gmail.com>
# Basado en zPortapapeles de Héctor J. Benítez Corredera <xebolax@gmail.com>
# This file is covered by the GNU General Public License.

#Idea original de Peter Vagner <peter.v@datagate.sk>

import globalPluginHandler
import addonHandler
import queueHandler
import ui
import gui
import api
import inputCore
import scriptHandler
import globalVars
import config
import textInfos
import controlTypes
from gui.settingsDialogs import NVDASettingsDialog, SettingsPanel
from gui import guiHelper, nvdaControls
from gui.nvdaControls import CustomCheckListBox
import speech
import watchdog
import core
from tones import beep
from keyboardHandler import KeyboardInputGesture
from NVDAObjects.UIA import UIA
# Temporary: test for suggestions list until NVDA 2021.3 requirement is in effect.
import NVDAObjects.UIA
import time
import nvwave
import wx
from threading import Thread
import os
import string
import re
from . import ajustes
from . import portapapeles as pt

addonHandler.initTranslation()
dirAddonPath = os.path.dirname(__file__)

def disableInSecureMode(decoratedCls):
	if globalVars.appArgs.secure:
		return globalPluginHandler.GlobalPlugin
	return decoratedCls

@disableInSecureMode
class GlobalPlugin(globalPluginHandler.GlobalPlugin):
	def __init__(self):
		super(GlobalPlugin, self).__init__()

		ajustes.setup()
		NVDASettingsDialog.categoryClasses.append(PortapapelesPanel)
		self.old = speech.getState()
		self.monitor = None
		self.monitorGame = None
		self._lastSeqBeforeCopy = 0
		ajustes._main = self
		
		# Inyectar una función en api para que otros complementos puedan avisar de copias automáticas
		# Esto es mucho más seguro que parchear copyToClip
		api.TCAPortapapeles_ignoreNextCopy = pt.ignore_next_copy
		
		# Parchear api.copyToClip para ignorar copias automáticas del corrector
		self._original_copyToClip = api.copyToClip
		def patched_copyToClip(text, isInternal=False):
			try:
				import sys
				# Solo ignoramos si el stack trace indica que el origen es el corrector
				curr_frame = sys._getframe(1)
				while curr_frame:
					module_name = curr_frame.f_globals.get('__name__', "").lower()
					filename = curr_frame.f_code.co_filename.lower()
					if "corrector" in module_name or "corrector" in filename:
						if any(x in filename for x in ["globalplugins", "addons", "complementos"]):
							pt.ignore_next_copy()
							break
					if any(x in module_name for x in ["virtualbuffer", "scripthandler", "keyboardhandler", "nvdaobjects", "appmodules", "script"]):
						break
					curr_frame = curr_frame.f_back
			except:
				pass
			return self._original_copyToClip(text, isInternal)
		api.copyToClip = patched_copyToClip
		
		if hasattr(globalVars, 'TCAPortapapeles'):
			self.postStartupHandler()
		core.postNvdaStartup.register(self.postStartupHandler)
		globalVars.TCAPortapapeles = None

	def postStartupHandler(self):
		#pt.clean()
		if ajustes.isGame:
			if ajustes.historial:
				self.monitor = pt.ClipMonitor(ajustes.tiempoDict.get(ajustes.tiempo), daemon=True)
				self.monitor.start()
				self.monitor.pausar()
			self.monitorGame = pt.ClipMonitorGame(ajustes.tiempoDict.get(ajustes.tiempoLang), daemon=True)
			self.monitorGame.start()
		else:
			if ajustes.historial:
				self.monitor = pt.ClipMonitor(ajustes.tiempoDict.get(ajustes.tiempo), daemon=True)
				self.monitor.start()
			self.monitorGame = pt.ClipMonitorGame(ajustes.tiempoDict.get(ajustes.tiempoLang), daemon=True)
			self.monitorGame.start()
			self.monitorGame.pausar()

	def terminate(self):
		# Restaurar la función original al salir
		try:
			api.copyToClip = self._original_copyToClip
		except:
			pass
		NVDASettingsDialog.categoryClasses.remove(PortapapelesPanel)
		try:
			self.monitor.kill()
		except:
			pass
		try:
			self.monitorGame.kill()
		except:
			pass

		core.postNvdaStartup.unregister(self.postStartupHandler)
		super().terminate()

	def audioOn(self, actionKey):
		# actionKey es la clave fija (ej. "copy")
		fichero_nombre = ajustes.soundsDict.get(actionKey)
		if not fichero_nombre:
			return
			
		fichero = os.path.join(dirAddonPath, "Sonidos", fichero_nombre)
		if os.path.exists(fichero):
			nvwave.playWaveFile(fichero)
		return

	def audioOn(self, gesture):
		#Función para capturar la combinación de teclas pulsada y reproducir el audio correspondiente
		combo = "+".join(gesture.modifierNames).lower()+"+"+gesture.mainKeyName.lower()
		actionName = ajustes.messagesDict.get(combo)
		if not actionName:
			return
		
		fichero_nombre = ajustes.soundsDict.get(actionName)
		if not fichero_nombre:
			return
			
		fichero = os.path.join(dirAddonPath, "Sonidos", fichero_nombre)
		if os.path.exists(fichero):
			nvwave.playWaveFile(fichero)
		return

	def textSpy(self, obj, opcion=0):
		# Inicio código obtenido de Buscador de definiciones de la RAE (DLEChecker) de Antonio Cascales
		# Modificado para detectar también selección de archivos
		
		selectedText = ""
		hasTextSelection = False
		
		# Método 1: Detección tradicional de texto
		if hasattr(obj, 'treeInterceptor') and obj.treeInterceptor and not obj.treeInterceptor.passThrough:
			try:
				info = obj.treeInterceptor.makeTextInfo(textInfos.POSITION_SELECTION)
			except (RuntimeError, NotImplementedError):
				info = None
			if info and not info.isCollapsed:
				selectedText = info.text
				hasTextSelection = True
		else:
			try:
				selectedText = obj.selection.text
				if selectedText and selectedText != "":
					hasTextSelection = True
			except (RuntimeError, NotImplementedError):
				pass
		
		if hasTextSelection and selectedText != "":
			if opcion == 0:
				return True
			else:
				return selectedText
		
		# Método 2: Detección de archivos/elementos seleccionados
		try:
			# Para exploradores de Windows y listas
			if hasattr(obj, 'selectionContainer') and obj.selectionContainer:
				selection = obj.selectionContainer.selection
				if selection and len(selection) > 0:
					if opcion == 0:
						return True
					else:
						return f"{len(selection)} elemento(s) seleccionado(s)"
		except:
			pass
		
		# Método 3: Verificar estado de selección del objeto actual
		try:
			if hasattr(obj, 'states') and controlTypes.STATE_SELECTED in obj.states:
				if opcion == 0:
					return True
				else:
					return "Archivo seleccionado"
		except:
			pass
		return False

	def checkClipboardChanged(self, previousContent):
		# Verifica rápidamente si el portapapeles cambió (para selecciones no continuas)
		try:
			# Eliminado el retardo para mejorar respuesta inmediata
			newContent = pt.get()
			# Verificación simple y rápida
			return (newContent != previousContent and 
					newContent is not None and 
					newContent.strip() != "")
		except:
			return False

	def kill_simbols(self, texto):
		simbolos = string.punctuation + "¿¡"
		return re.sub('['+simbolos+']', "", texto).split()

	def contadorTexto(self, texto):
		caracteres = re.findall(r'[^\s]', texto)
		espacios = re.findall(r'[ ^\s]', texto)
		palabras = re.findall(r'\b\w+', texto)
		lineas = len(texto.splitlines())
		parrafos = [e for e in texto.strip().splitlines() if e.strip() == '']
		return [len(caracteres), len(espacios), len(palabras), lineas, [0 if len(parrafos)== 0 else len(parrafos) + 1]]

	def script_gestos(self, gesture):
		# Función que simulará la tecla pulsada y actuará ofreciendo la información.
		# Optimizada para evitar bloqueos en Word y mantener compatibilidad en Navegadores.
		
		obj = api.getFocusObject()
		combo = "+".join(gesture.modifierNames).lower()+"+"+gesture.mainKeyName.lower()
		actionName = ajustes.messagesDict.get(combo)
		app = getattr(obj, 'appModule', None) if obj else None
		appName = getattr(app, 'appName', None) if app else ""

		# Capturamos el número de secuencia ANTES de la acción para verificar si cambió después
		self._lastSeqBeforeCopy = pt.get_sequence()

		# En consolas de comandos (cmd, python, etc.), Control+C es señal de interrupción.
		# Pasamos el gesto directamente sin interceptar para no romper esa funcionalidad.
		isConsole = obj and getattr(obj, 'windowClassName', '') in ('ConsoleWindowClass', 'CASCADIA_HOSTING_WINDOW_CLASS') \
			or (obj and 'Console' in type(obj).__name__)
		if isConsole and combo == "control+c":
			gesture.send()
			return

		if appName == "whatsapp.root" and combo == "control+c":
			try:
				if hasattr(app, "script_copyMessage"):
					app.script_copyMessage(gesture)
					return
			except:
				pass
		
		# Determinar si es Word o Consola para aplicar lógica simplificada
		isWord = obj and appName == 'winword'
		
		# Verificamos si es una aplicación web o Electron (Chromium, ChatGPT, etc.)
		is_web_app = "chromium" in appName.lower() or "electron" in appName.lower() or "chatgpt" in appName.lower() or "pinokio" in appName.lower()
		# Determinamos si estamos en modo lectura (Browse Mode)
		is_browse_mode = obj and obj.treeInterceptor and obj.treeInterceptor.isReady and not obj.treeInterceptor.passThrough

		# 1. Ejecución de la acción
		if isConsole and combo == "control+c":
			gesture.send()
			return

		if isWord or (is_web_app and not is_browse_mode):
			# En Word y aplicaciones Web/Electron en modo foco, enviar la tecla directamente
			gesture.send()
		else:
			# Para el resto (incluyendo navegadores en modo lectura), buscamos el script de NVDA
			func = None
			target = None
			try:
				if obj.treeInterceptor and obj.treeInterceptor.isReady:
					# Si estamos en modo foco (passThrough activo), evitamos que el treeInterceptor maneje la selección total
					if not (actionName == _("Seleccionar todo") and obj.treeInterceptor.passThrough):
						func = scriptHandler._getObjScript(obj.treeInterceptor, gesture, [])
						target = obj.treeInterceptor
				if not func:
					func = scriptHandler._getObjScript(obj, gesture, [])
					target = obj
			except: pass
			
			if func: func(target)
			else: gesture.send()

		if not ajustes.isActivo:
			return

		# 2. Feedback auditivo y de voz (Asíncrono para no bloquear la UI)
		def delayedFeedback():
			if actionName == _("Seleccionar todo"):
				# En Word no comprobamos selección para evitar lag
				if ajustes.voz: ui.message(actionName)
				if ajustes.audio: self.audioOn(gesture)
				return

			if actionName == _("Copiar"):
				# Verificación visual rápida (solo si no es Word/WebFocus, para evitar falsos "Sin selección")
				if not isWord and not (is_web_app and not is_browse_mode) and self.textSpy(obj):
					if ajustes.voz: ui.message(actionName)
					if ajustes.audio: self.audioOn(gesture)
				else:
					# Si es Word o modo foco web, esperamos al portapapeles
					wx.CallLater(300, checkActualCopy)
				return

			# Para el resto (Pegar, Cortar, etc.)
			if actionName:
				if ajustes.voz: ui.message(actionName)
				if ajustes.audio: self.audioOn(gesture)

		def checkActualCopy():
			# Verificación final mediante el portapapeles
			# La prueba definitiva es el cambio en el número de secuencia
			if pt.get_sequence() != self._lastSeqBeforeCopy:
				if ajustes.voz: ui.message(_("Copiar"))
				if ajustes.audio: self.audioOn(gesture)
			else:
				# Si el número no cambió, es que NO se copió nada nuevo
				# En campos web editables o aplicaciones Electron, no somos pesados con el mensaje de "Sin selección"
				if not (is_web_app and not is_browse_mode):
					if ajustes.voz: ui.message(_("Sin selección"))

		# Ejecutamos el feedback con un retraso prudencial (200ms es seguro)
		wx.CallLater(200, delayedFeedback)

	# Translators: Descripción para el dialogo de Gestos de entrada de NVDA
	script_gestos.__doc__ = _("Teclas predefinidas del portapapeles (cambiar solo en distribuciones de portapapeles distinto)")
	# Translators: Nombre para la categoría en el dialogo de Gestos de entrada de NVDA
	script_gestos.category = _("TCA-Portapapeles")
	__gestures = {
		"kb:control+a": "gestos",
		"kb:control+c": "gestos",
		"kb:control+e": "gestos",
		"kb:control+v": "gestos",
		"kb:control+x": "gestos",
		"kb:control+y": "gestos",
		"kb:control+z": "gestos",
	}

	# Translators: Descripción para el dialogo de Gestos de entrada de NVDA
	@scriptHandler.script(gesture=None, description= _("Muestra la ventana de historial del portapapeles"),
		# Translators: Nombre para la categoría en el dialogo Gestos de entrada de NVDA
		category= _("TCA-Portapapeles"))
	def script_Run(self, event):
		# Función para mostrar la ventana del historial. Contempla distintos errores como ventana ya abierta, opción no configurada o no hay nada en el historial.
		# Sincronizamos con la configuración real antes de comprobar
		ajustes.historial = ajustes.getConfig("historial")
		
		# Si el monitor no existe (porque se activó después de arrancar), lo creamos
		if ajustes.historial and self.monitor is None:
			self.monitor = pt.ClipMonitor(ajustes.tiempoDict.get(ajustes.tiempo), daemon=True)
			self.monitor.start()

		if ajustes.isGame:
			msg = \
_("""El modo juego esta activado.

Desactívelo para usar esta opción.""")
			ui.message(msg)
		else:
			if ajustes.historial == True:
				if len(self.monitor.historial) == 0:
					# Translators: Mensaje informativo de que el historial se encuentra vacío
					msg = \
_("""No hay nada en el historial de TCA-Portapapeles.""")
					ui.message(msg)
				else:
					if ajustes.winOn == False:
						HiloComplemento(1)
					else:
						# Translators: Mensaje informativo el cual le dice al usuario que no es posible abrir 2 ventanas del historial a la vez
						msg = \
_("""Ya hay una ventana del historial o de copia de texto abierta.

No es posible tener dos ventanas a la vez.""")
						ui.message(msg)
			else:
				# Translators: Mensaje informativo que le indica al usuario que el historial no esta activado y como proceder si desea usarlo
				msg = \
_("""El historial del portapapeles está desactivado.

Esta función no está disponible.""")
				ui.message(msg)

	# Translators: Descripción para el dialogo de Gestos de entrada de NVDA
	@scriptHandler.script(gesture=None, description= _("Activar o desactivar las propiedades de TCA-Portapapeles"),
		# Translators: Nombre para la categoría en el dialogo Gestos de entrada de NVDA
		category= _("TCA-Portapapeles"))
	def script_power(self, event):
		if ajustes.isGame:
			msg = \
_("""El modo juego esta activado.

Desactívelo para usar esta opción.""")
			ui.message(msg)
		else:
			if ajustes.isActivo:
				ajustes.setConfig("activado", False)
				ajustes.isActivo = False
				ui.message(_("TCA-Portapapeles desactivado"))
				beep(100,150)
			else:
				ajustes.setConfig("activado", True)
				ajustes.isActivo = True
				ui.message(_("TCA-Portapapeles activado"))
				beep(400,150)

	# Translators: Descripción para el dialogo de Gestos de entrada de NVDA
	@scriptHandler.script(gesture=None, description= _("Activar o desactivar modo juego"),
		# Translators: Nombre para la categoría en el dialogo Gestos de entrada de NVDA
		category= _("TCA-Portapapeles"))
	def script_games(self, event):

		if ajustes.winOn:
			msg = \
_("""Tiene una ventana de historial o de copia de texto abierta.

Para ejecutar el modo juego ciérrela primero.""")
			ui.message(msg)
			return

		pt.clean()
		if ajustes.isGame:
			if ajustes.getConfig("historial"):
				self.monitor.reanudar()
			ajustes.voz = ajustes.getConfig("voz")
			ajustes.audio = ajustes.getConfig("audio")
			ajustes.historial = ajustes.getConfig("historial")
			ajustes.tiempo = ajustes.getConfig("tiempo")
			ajustes.sndHistorial = ajustes.getConfig("sonidoHistorial")
			ajustes.talkPaste = ajustes.getConfig("vozCopiado")
			ajustes.setConfig("game", False)
			ajustes.isGame = False
			ajustes.isActivo = ajustes.getConfig("activado")
			ajustes.tiempoLang = ajustes.getConfig("tiempoLang")
			ajustes.langTrans = ajustes.getConfig("langTrans")
			self.monitorGame.pausar()
			ui.message(_("Modo juego de TCA-Portapapeles desactivado"))
			beep(100,150)
		else:
			if ajustes.getConfig("historial"):
				self.monitor .pausar()
			ajustes.voz = False
			ajustes.audio = False
			ajustes.historial = False
			ajustes.tiempo = ajustes.getConfig("tiempo")
			ajustes.sndHistorial = False
			ajustes.talkPaste = False
			ajustes.setConfig("game", True)
			ajustes.isGame = True
			ajustes.isActivo = ajustes.getConfig("activado")
			ajustes.tiempoLang = ajustes.getConfig("tiempoLang")
			ajustes.langTrans = ajustes.getConfig("langTrans")
			self.monitorGame.reanudar()
			ui.message(_("Modo juego de TCA-Portapapeles activado"))
			beep(400,150)

	# Translators: Descripción para el dialogo de Gestos de entrada de NVDA
	@scriptHandler.script(gesture=None, description= _("Leer portapapeles"),
		# Translators: Nombre para la categoría en el dialogo Gestos de entrada de NVDA
		category= _("TCA-Portapapeles"))
	def script_readClipboard(self, event):
		HiloComplemento(2)

	# Translators: Descripción para el dialogo de Gestos de entrada de NVDA
	@scriptHandler.script(gesture=None, description= _("Estadísticas del texto seleccionado"),
		# Translators: Nombre para la categoría en el dialogo Gestos de entrada de NVDA
		category= _("TCA-Portapapeles"))
	def script_lenTexto(self, event):
		HiloComplemento(4, self)

	@scriptHandler.script(gesture=None, description= _("Ejecuta el dialogo para copiar al portapapeles parte de un texto seleccionado"),
		# Translators: Nombre para la categoría en el dialogo Gestos de entrada de NVDA
		category= _("TCA-Portapapeles"))
	def script_bloqueClipboard(self, event):
		if ajustes.isGame:
			msg = \
_("""El modo juego esta activado.

Desactívelo para usar esta opción.""")
			ui.message(msg)
		else:
			if ajustes.winOn == False:
				obj = api.getFocusObject()
				if not obj:
					return 

				if obj.windowClassName == 'ConsoleWindowClass':
					return

				z = self.textSpy(obj, 1)
				if z == False:
					ui.message(_("Sin selección"))
					return
				else:
					lista = self.kill_simbols(z)
					if len(lista) == 1:
						ui.message(_("Solo tiene un elemento seleccionado, esta opción necesita más de un elemento para usarse"))
						return
					else:
						HiloComplemento(3, lista)
			else:
				# Translators: Mensaje informativo el cual le dice al usuario que no es posible abrir 2 ventanas del historial a la vez
				msg = \
_("""Ya hay una ventana del historial o de copia de texto abierta.

No es posible tener dos ventanas a la vez.""")
				ui.message(msg)

class PortapapelesPanel(SettingsPanel):

	# Translators: Titulo del panel del complemento en el dialogo de opciones de NVDA
	title = _("Opciones de TCA-Portapapeles")

	def makeSettings(self, sizer):

		helper=guiHelper.BoxSizerHelper(self, sizer=sizer)
		if ajustes.isGame == False:
			# Translators: Descripción para el checkbox de opciones
			self.historialChk = helper.addItem(wx.CheckBox(self, label=_("Activar historial del portapapeles")))
			self.historialChk.Value = ajustes.historial
			
			# Translators: Descripción para el checkbox de opciones
			self.vozChk = helper.addItem(wx.CheckBox(self, label=_("Activar o desactivar anuncios hablados del portapapeles")))
			self.vozChk.Value = ajustes.voz
			# Translators: Descripción para el checkbox de opciones
			self.audioChk = helper.addItem(wx.CheckBox(self, label=_("Activar o desactivar sonidos del portapapeles")))
			self.audioChk.Value = ajustes.audio
			# Translators: Descripción de la etiqueta del choice de opciones
			self.choiceTimer = helper.addLabeledControl(_("Elija un tiempo para actualizar el monitor del portapapeles"), wx.Choice, choices=ajustes.tiempoChk)
			# Translators: Descripción para el checkbox de opciones
			self.sndHistorialChk = helper.addItem(wx.CheckBox(self, label=_("Notificar con un sonido cada vez que se agregue algo al historial")))
			self.sndHistorialChk.Value = ajustes.sndHistorial
			# Translators: Descripción para el checkbox de opciones
			self.vozCopiadoChk = helper.addItem(wx.CheckBox(self, label=_("Hablar lo copiado al portapapeles y agregado al Historial")))
			self.vozCopiadoChk.Value = ajustes.talkPaste

			# El historial ahora está activado por defecto
			self.choiceTimer.Enable()
			self.sndHistorialChk.Enable()
			self.vozCopiadoChk.Enable()

			self.choiceTimer.Selection = ajustes.tiempo
			self.tempTiempo = ajustes.tiempo

		# Translators: Descripción de la etiqueta del choice de opciones
		self.choiceTimerGame = helper.addLabeledControl(_("Elija un tiempo para actualizar el monitor del portapapeles para el modo juego"), wx.Choice, choices=ajustes.tiempoChk)
		# Translators: Descripción de la etiqueta del choice de opciones
		self.choiceLang = helper.addLabeledControl(_("Elija un idioma destino para la traducción en modo juego"), wx.Choice, choices=ajustes.langLST)
		self.choiceTimerGame.Selection = ajustes.tiempoLang
		self.choiceLang.Selection = ajustes.langTrans
		self.tempTiempoGame = ajustes.tiempoLang



	def onSave(self):
		if ajustes.isGame == False:
			ajustes.setConfig("historial", self.historialChk.Value)
			ajustes.historial = self.historialChk.Value
			ajustes.setConfig("voz", self.vozChk.Value)
			ajustes.voz = self.vozChk.Value
			ajustes.setConfig("audio", self.audioChk.Value)
			ajustes.audio = self.audioChk.Value
			ajustes.setConfig("tiempo", self.choiceTimer.Selection)
			ajustes.tiempo =self.choiceTimer.Selection
			ajustes.setConfig("sonidoHistorial", self.sndHistorialChk.Value)
			ajustes.sndHistorial = self.sndHistorialChk.Value
			ajustes.setConfig("vozCopiado", self.vozCopiadoChk.Value)
			ajustes.talkPaste = self.vozCopiadoChk.Value


		ajustes.setConfig("tiempoLang", self.choiceTimerGame.Selection)
		ajustes.tiempoLang =self.choiceTimerGame.Selection
		ajustes.setConfig("langTrans", self.choiceLang.Selection)
		ajustes.langTrans =self.choiceLang.Selection
		if ajustes.isGame:
			if self.tempTiempoGame ==ajustes.tiempoLang:
				pass
			else:
				ajustes._main.monitorGame.SetTimer(ajustes.tiempoDict.get(ajustes.tiempoLang))

	def onPanelActivated(self):
		self.originalProfileName = config.conf.profiles[-1].name
		config.conf.profiles[-1].name = None
		self.Show()

	def onPanelDeactivated(self):
		config.conf.profiles[-1].name = self.originalProfileName
		self.Hide()

class HistorialDialogo(wx.Dialog):
	def _calculatePosition(self, width, height):
		w = wx.SystemSettings.GetMetric(wx.SYS_SCREEN_X)
		h = wx.SystemSettings.GetMetric(wx.SYS_SCREEN_Y)
		# Centre of the screen
		x = w / 2
		y = h / 2
		# Minus application offset
		x -= (width / 2)
		y -= (height / 2)
		return (x, y)

	def __init__(self, parent):

		WIDTH = 800
		HEIGHT = 600
		pos = self._calculatePosition(WIDTH, HEIGHT)

		# Translators: Titulo de la ventana de dialogo del Historial
		super(HistorialDialogo, self).__init__(parent, -1, title=_("Historial del Portapapeles"),pos = pos, size = (WIDTH, HEIGHT))

		ajustes.winOn = True
		# Extraemos solo el texto para mostrar en el ListBox
		self.datosCompletos = ajustes._main.monitor.historial
		self.listaTemporal = [d['text'] if isinstance(d, dict) else d for d in self.datosCompletos]
		
		self.panel_1 = wx.Panel(self, wx.ID_ANY)

		sizer_1 = wx.BoxSizer(wx.VERTICAL)

		# Translators: Etiqueta para el listbox con atajo de tecla Alt+H
		label_1 = wx.StaticText(self.panel_1, wx.ID_ANY, _("&Historial:"))
		sizer_1.Add(label_1, 0, wx.EXPAND, 0)

		self.listbox = wx.ListBox(self.panel_1, 1, choices=self.listaTemporal, style=wx.LB_SINGLE | wx.LB_NEEDED_SB)
		self.listbox.SetSelection(0)
		self.listbox.Bind(wx.EVT_LISTBOX_DCLICK, self.onPegar)
		sizer_1.Add(self.listbox, 1, wx.ALL | wx.EXPAND, 0)

		sizer_2 = wx.BoxSizer(wx.HORIZONTAL)
		sizer_1.Add(sizer_2, 0, wx.EXPAND, 0)

		# Translators: Nombre del botón con tecla de atajo Alt+B
		self.borrarBTN = wx.Button(self.panel_1, 101, _("&Borrar"))
		sizer_2.Add(self.borrarBTN, 0, wx.ALIGN_BOTTOM, 0)

		# Translators: Nombre del botón con tecla de atajo Alt+T
		self.borrarAllBTN = wx.Button(self.panel_1, 102, _("Borrar &todo"))
		sizer_2.Add(self.borrarAllBTN, 0, wx.BOTTOM, 0)

		# Translators: Nombre del botón con tecla de atajo Alt+R
		self.refrescarBTN = wx.Button(self.panel_1, 103, _("&Refrescar"))
		sizer_2.Add(self.refrescarBTN, 0, wx.BOTTOM, 0)

		# Translators: Nombre del botón con tecla de atajo Alt+C
		self.cerrarBTN = wx.Button(self.panel_1, wx.ID_CANCEL, _("&Cerrar"))
		sizer_2.Add(self.cerrarBTN, 0, wx.BOTTOM, 0)

		self.panel_1.SetSizer(sizer_1)

		self.Layout()
		self.CenterOnScreen()

		self.cargaEventos()

	def cargaEventos(self):
		# Función para tener todas las definiciones juntas
		self.Bind(wx.EVT_BUTTON,self.onBotones)
		self.Bind(wx.EVT_BUTTON, self.onSalir, id=wx.ID_CANCEL)
		self.Bind(wx.EVT_CLOSE, self.onSalir)
		self.Bind(wx.EVT_CHAR_HOOK, self.OnKeyEvent)

	def SetClipboardTextTime(self, text):
		# Función utilizada para copiar al portapapeles después de ocultar la ventana del historial
		pt.clean()
		self.SetClipboardText(text)

	def SetClipboardText(self, text):
		# Función utilizada para copiar al portapapeles
		pt.put(text)

	def GetClipboardText(self):
		# Función utilizada para pegar del portapapeles
		return pt.get()

	def onRefrescar(self):
		# Función utilizada para refrescar el listbox del historial
		self.datosCompletos = ajustes._main.monitor.historial
		if len(self.datosCompletos) == 0:
			self.onSalir(None)
		else:
			self.listbox.Clear()
			self.listaTemporal = [d['text'] if isinstance(d, dict) else d for d in self.datosCompletos]
			self.listbox.Append(self.listaTemporal)
			self.listbox.SetSelection(0)
			self.listbox.SetFocus()

	def onBorrar(self):
		# Función utilizada para borrar el item seleccionado del historial
		total = len(self.datosCompletos)
		totalTemporal = self.listbox.GetCount()
		indice = self.listbox.GetSelection()
		if total == totalTemporal:
			ajustes._main.monitor.borrar(indice)
			self.onRefrescar()
		else:
			ajustes._main.monitor.borrar(total - totalTemporal + indice)
			self.onRefrescar()

	def onBotones(self, event):
		# Función para manejar los botones del cuadro de dialogo del historial
		botonID = event.GetEventObject().GetId()
		if botonID == 101:
			self.onBorrar()
		elif botonID == 102:
			ajustes._main.monitor.borrarTodo()
			self.onRefrescar()
		elif botonID == 103:
			self.onRefrescar()

	def onPegar(self, event):
		# Función que pegara al foco el item que tengamos seleccionado en el listbox del historial
		ajustes._main.monitor.pausar()
		self.Hide()
		event.Skip()
		
		# Obtenemos los datos completos (con formatos) en lugar de solo texto
		indice = self.listbox.GetSelection()
		data = self.datosCompletos[indice]
		
		# Source code taken from: frequentText add-on for NVDA. Written by Rui Fontes and Ângelo Abrantes
		try:
			# Guardamos el estado actual del portapapeles
			clipboardBackup = pt.get_full_data()
		except:
			clipboardBackup = None
			
		# Restauramos todos los formatos del elemento seleccionado
		pt.put_full_data(data)
		
		time.sleep(0.1)
		api.processPendingEvents(False)
		focus = api.getFocusObject()
		if focus.windowClassName == "ConsoleWindowClass":
			# Windows console window - Control+V doesn't work here, so using an alternative method here
			WM_COMMAND = 0x0111
			watchdog.cancellableSendMessage(focus.windowHandle, WM_COMMAND, 0xfff1, 0)
		else:
			if ajustes.voz:
				# Translators: Mensaje informativo de pegado al foco
				ui.message(_("Pegado al foco."))
			try:
				KeyboardInputGesture.fromName("Control+v").send()
			except:
				# Solución para teclados con caracteres cirilicos.
				KeyboardInputGesture.fromName("shift+insert").send()

		# Restauramos el portapapeles original después de pegar
		try:
			core.callLater(350, lambda: pt.put_full_data(clipboardBackup))
		except:
			pass
		core.callLater(450, lambda: ajustes._main.monitor.reanudar())
		self.onSalir(None)

	def OnKeyEvent(self, event):
		# Función de control del teclado
		foco = wx.Window.FindFocus().GetId()
		if event.GetUnicodeKey() in [wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER]:
			if foco == 1:
				wx.CallAfter(self.onPegar, event)
				event.Skip()
		elif event.GetUnicodeKey() == wx.WXK_ESCAPE:
			self.onSalir(None)
		else:
			event.Skip()

	def onSalir(self, event):
		# Función para cerrar correctamente el dialogo del historial
		ajustes.winOn = False
		self.Destroy()
		gui.mainFrame.postPopup()

class ParteTextoDialogo(wx.Dialog):
	def _calculatePosition(self, width, height):
		w = wx.SystemSettings.GetMetric(wx.SYS_SCREEN_X)
		h = wx.SystemSettings.GetMetric(wx.SYS_SCREEN_Y)
		# Centre of the screen
		x = w / 2
		y = h / 2
		# Minus application offset
		x -= (width / 2)
		y -= (height / 2)
		return (x, y)

	def __init__(self, parent, datos):

		WIDTH = 800
		HEIGHT = 600
		pos = self._calculatePosition(WIDTH, HEIGHT)

		# Translators: Titulo de la ventana de dialogo del Historial
		super(ParteTextoDialogo, self).__init__(parent, -1, title=_("Selector de trozos de texto para copiar al portapapeles"),pos = pos, size = (WIDTH, HEIGHT))

		ajustes.winOn = True
		self.listaTemporal = datos

		self.panel_1 = wx.Panel(self, wx.ID_ANY)

		sizer_1 = wx.BoxSizer(wx.VERTICAL)

		label_1 = wx.StaticText(self.panel_1, wx.ID_ANY, _("&Texto para seleccionar:"))
		sizer_1.Add(label_1, 0, wx.EXPAND, 0)

		self.listboxPalabras = CustomCheckListBox(self.panel_1, wx.ID_ANY, choices=self.listaTemporal)
		self.listboxPalabras.SetSelection(0)
		sizer_1.Add(self.listboxPalabras, 1, wx.EXPAND, 0)

		sizer_2 = wx.BoxSizer(wx.HORIZONTAL)
		sizer_1.Add(sizer_2, 1, wx.EXPAND, 0)

		self.copiarBTN = wx.Button(self.panel_1, 101, _("&Copiar al portapapeles lo seleccionado\n"))
		sizer_2.Add(self.copiarBTN, 2, wx.EXPAND, 0)

		self.cerrarBTN = wx.Button(self.panel_1, wx.ID_CANCEL, _("Cerrar"))
		sizer_2.Add(self.cerrarBTN, 2, wx.EXPAND, 0)

		self.panel_1.SetSizer(sizer_1)

		self.Layout()
		self.cargaEventos()

	def cargaEventos(self):
		# Función para tener todas las definiciones juntas
		self.Bind(wx.EVT_BUTTON,self.onBotones)
		self.Bind(wx.EVT_BUTTON, self.onSalir, id=wx.ID_CANCEL)
		self.Bind(wx.EVT_CLOSE, self.onSalir)
		self.Bind(wx.EVT_CHAR_HOOK, self.OnKeyEvent)

	def onBotones(self, event):
		id = event.GetId()
		if id == 101:
			seleccion = [i for i in range(self.listboxPalabras.GetCount()) if self.listboxPalabras.IsChecked(i)]
			if len(seleccion) == 0:
				msg = \
_("""No tiene seleccionada ninguna palabra.

Seleccione al menos una para copiar al portapapeles.""")
				gui.messageBox(msg, _("Información"), wx.ICON_INFORMATION)
				self.listboxPalabras.SetFocus()
				return
			else:
				pt.put(" ".join([x for x in [self.listaTemporal[i] for i in seleccion]]))
				self.onSalir(None)

	def OnKeyEvent(self, event):
		# Función de control del teclado
		if event.GetUnicodeKey() == wx.WXK_ESCAPE:
			self.onSalir(None)
		else:
			event.Skip()

	def onSalir(self, event):
		# Función para cerrar correctamente el dialogo del texto a trozos
		ajustes.winOn = False
		self.Destroy()
		gui.mainFrame.postPopup()

class HiloComplemento(Thread):
#Clase que manejara la visualización del dialogo del historial en un hilo separado de NVDA
	def __init__(self, opcion, datos=None):
		super(HiloComplemento, self).__init__()

		self.opcion = opcion
		self.datos = datos

		self.daemon = True
		self.start()

	def run(self):
		def HistorialDLG():
			self._MainWindows = HistorialDialogo(gui.mainFrame)
			gui.mainFrame.prePopup()
			self._MainWindows.Show()

		def lectorPortapapeles():
			get = pt.get()
			if get:
				ui.message(get)
			else:
				ui.message(_("No hay texto en el portapapeles"))

		def textoTrozos():
			self._MainWindows = ParteTextoDialogo(gui.mainFrame, self.datos)
			gui.mainFrame.prePopup()
			self._MainWindows.Show()

		def textoContar():
			obj = api.getFocusObject()
			if not obj:
				return 

			if obj.windowClassName == 'ConsoleWindowClass':
				return

			z = self.datos.textSpy(obj, 1)
			if z == False:
				ui.message(_("Sin selección"))
				return
			else:
				x = self.datos.contadorTexto(z)
				msg = \
_("""{} Caracteres (sin espacios).
{} Caracteres (con espacios).
{} {}.
{} {}.
{} {}.""").format(
	x[0],
	x[0] + x[1],
	x[2], [_("Palabra") if x[2] <= 1 else _("Palabras")],
	x[3], [_("Línea") if x[3] <= 1 else _("Líneas")],
	x[4], [_("Párrafos") if x[4] == 0 else [_("Párrafo") if x[4] == 1 else _("Párrafos")]],
	)
				ui.message(msg)

		if self.opcion == 1:
			wx.CallAfter(HistorialDLG)
		elif self.opcion == 2:
			wx.CallAfter(lectorPortapapeles)
		elif self.opcion == 3:
			wx.CallAfter(textoTrozos)
		elif self.opcion == 4:
			wx.CallAfter(textoContar)

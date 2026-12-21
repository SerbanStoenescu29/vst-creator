#include "PluginEditor.h"

VstAiDemoAudioProcessorEditor::VstAiDemoAudioProcessorEditor(VstAiDemoAudioProcessor& processor)
    : juce::AudioProcessorEditor(&processor),
      processorRef(processor),
      delayTimeAttachment(processor.apvts, "delayTime", delayTimeKnob)
{
    // Configure knob
    delayTimeKnob.setSliderStyle(juce::Slider::Rotary);
    delayTimeKnob.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 80, 20);
    addAndMakeVisible(delayTimeKnob);

    // Configure label
    delayTimeLabel.setText("Delay Time", juce::dontSendNotification);
    delayTimeLabel.setJustificationType(juce::Justification::centred);
    delayTimeLabel.attachToComponent(&delayTimeKnob, false);
    addAndMakeVisible(delayTimeLabel);

    setSize(300, 260);
}

void VstAiDemoAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colours::darkgrey);
    g.setColour(juce::Colours::white);
    g.setFont(18.0f);
    g.drawFittedText("Simple Delay", getLocalBounds().removeFromTop(40), juce::Justification::centred, 1);
}

void VstAiDemoAudioProcessorEditor::resized()
{
    auto area = getLocalBounds().reduced(20);
    area.removeFromTop(40); // space for title

    // Label is attached above the knob, give the knob the remaining area
    const int knobSize = 150;
    auto knobArea = area.withSizeKeepingCentre(knobSize, knobSize + 40);
    delayTimeKnob.setBounds(knobArea.translated(0, 20));
}
